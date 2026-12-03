"""Recall against Reference A.

For each reference point, a word-overlap shortlist picks the claims most
likely to match, and a judge model says which of them make the same point.

Each source of claims (one reader, or one single-call baseline) is judged on
its own: one call per reference point and source, with that source's shortlist
and nothing else. A source's score therefore depends only on its own claims.
Adding or changing another source cannot move it, and its judgments stay
cached. (Two earlier designs failed on the dev set. One shortlist over all
claims let near-identical claims crowd each other out. One pooled list for all
sources made the judge stricter as the list grew, so scores fell every time a
configuration was added.)

A configuration built from sources, such as two readers merged, is scored from
its sources' judgments.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

from pca.llm import SONNET, Request, Result
from pca.prompts import load_prompt
from pca.schemas import Claim, ReferenceClaim

SHORTLIST = 6  # candidates shown to the judge in one call
_WORD = re.compile(r"[a-z0-9]+(?:[.-][a-z0-9]+)*")
_STOP = frozenset("""a an the of to in on for and or that this these those is are was were be been being it its as at by
with from not no should would could may must shall will can do does did has have had their they them we our us
commenter commenters comment comments rule proposed agency one two several some stated asked said""".split())

SCHEMA = {
    "type": "object",
    "properties": {
        "same": {"type": "array", "items": {"type": "integer"}},
        "related": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["same", "related"],
    "additionalProperties": False,
}


@dataclass
class Match:
    reference_id: str
    candidates: list[str] = field(default_factory=list)  # claim_ids shown to the judge, in order
    same: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    judged: bool = True


def tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1]


def shortlist(reference: ReferenceClaim, claims: list[Claim], k: int = SHORTLIST) -> list[Claim]:
    """The k claims with the highest TF-IDF cosine similarity to the reference point."""
    if not claims:
        return []
    documents = [Counter(tokens(c.text)) for c in claims]
    frequency = Counter(word for document in documents for word in document)
    idf = {word: math.log((1 + len(claims)) / (1 + count)) + 1 for word, count in frequency.items()}
    query = Counter(tokens(f"{reference.summary or ''} {reference.text}"))

    def weigh(counter):
        vector = {w: n * idf.get(w, 1.0) for w, n in counter.items()}
        norm = math.sqrt(sum(v * v for v in vector.values())) or 1.0
        return vector, norm

    query_vector, query_norm = weigh(query)
    scored = []
    for index, document in enumerate(documents):
        vector, norm = weigh(document)
        dot = sum(value * query_vector.get(word, 0.0) for word, value in vector.items())
        scored.append((dot / (norm * query_norm), -index))
    ranked = sorted(range(len(claims)), key=lambda i: scored[i], reverse=True)
    return [claims[i] for i in ranked[:k] if scored[i][0] > 0]


def build_request(reference: ReferenceClaim, candidates: list[Claim], model: str = SONNET) -> Request:
    listing = "\n".join(f"[{n}] {c.text}" for n, c in enumerate(candidates, start=1))
    user = (
        f"REFERENCE POINT\n{reference.summary}\n\n"
        f"AGENCY'S WORDING\n{reference.text[:1500]}\n\n"
        f"CANDIDATE CLAIMS\n{listing}"
    )
    return Request(model=model, system=load_prompt("match_judge"), user=user, schema=SCHEMA,
                   purpose="match_judge", max_tokens=3000, expected_output_tokens=40)


Prepared = dict[str, list[tuple[Request, list[Claim]]]]


def prepare(references: list[ReferenceClaim], sources: dict[str, list[Claim]], model: str = SONNET) -> Prepared:
    """reference claim_id -> one (request, candidates) per source that has anything worth judging."""
    prepared: Prepared = {}
    for reference in references:
        calls = []
        for claims in sources.values():
            candidates = shortlist(reference, claims)
            if candidates:
                calls.append((build_request(reference, candidates, model), candidates))
        prepared[reference.claim_id] = calls
    return prepared


def requests_of(prepared: Prepared) -> list[Request]:
    return [request for calls in prepared.values() for request, _ in calls]


def collect(prepared: Prepared, results: dict[str, Result]) -> list[Match]:
    """One Match per reference point, combining the judgments of every source.

    If any of a point's judgments is missing, the point is marked unjudged and
    left out of recall for every configuration, so they stay comparable.
    """
    matches = []
    for reference_id, calls in prepared.items():
        match = Match(reference_id)
        for request, candidates in calls:
            ids = [c.claim_id for c in candidates]
            match.candidates.extend(ids)
            result = results.get(request.key)
            if result is None or not result.ok:
                match.judged = False
                continue
            pick = lambda key: [ids[n - 1] for n in dict.fromkeys(result.data.get(key, []))  # noqa: E731
                                if isinstance(n, int) and 1 <= n <= len(ids)]
            same = pick("same")
            match.same.extend(same)
            match.related.extend(i for i in pick("related") if i not in same)
        matches.append(match)
    return matches


def recall(matches: list[Match], claim_ids: set[str]) -> float | None:
    """Share of judged reference points for which the given claims include a 'same' match."""
    judged = [m for m in matches if m.judged]
    if not judged:
        return None
    return sum(1 for m in judged if any(c in claim_ids for c in m.same)) / len(judged)
