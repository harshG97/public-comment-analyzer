"""Readers: extract claims from one comment at a time.

A long comment is read in parts, one call per part, so nothing is cut off.
Sentence numbers run through the whole comment, so a claim from any part
points at the right sentences.

A reader cites sentence numbers, never retyped quotes, so every claim's
evidence is verbatim by construction. Anything the model returns that does not
check out against the comment is dropped here, in code.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pca.llm import Request, Result
from pca.prompts import load_prompt
from pca.schemas import Claim, Comment, Docket, Provision, Sentence

MIN_COMMENT_CHARS = 30  # shorter texts ("See attached") carry no claim worth a call
PART_CHARS = 32_000     # most text one call reads; a longer comment is split into parts of this size
# Two ways of going through a comment. Both produce the same kind of claim, so
# two readers that differ only in strategy can be merged and compared.
STRATEGIES = {
    "comment": "reader",               # read the comment start to end, list each point as it appears
    "provision": "reader_provisions",  # go provision by provision, then sweep for everything else
}
GROUPS = ["individual", "industry", "advocacy", "expert", "government", "law_firm", "labor", "other"]

SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "stance": {"type": "string", "enum": ["support", "oppose", "modify", "unclear"]},
                    "sentence_ids": {"type": "array", "items": {"type": "integer"}},
                    "provision_numbers": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["text", "stance", "sentence_ids", "provision_numbers"],
                "additionalProperties": False,
            },
        },
        "commenter_group": {"type": "string", "enum": GROUPS},
    },
    "required": ["claims", "commenter_group"],
    "additionalProperties": False,
}


@dataclass
class ReaderOutput:
    claims: dict[str, list[Claim]] = field(default_factory=dict)   # comment_id -> claims
    groups: dict[str, str] = field(default_factory=dict)           # comment_id -> commenter group, as read
    failed: list[str] = field(default_factory=list)                # comments with no usable reply at all
    partial: list[str] = field(default_factory=list)               # long comments where some parts failed
    skipped: list[str] = field(default_factory=list)               # comments too short to read
    dropped_claims: int = 0                                        # claims removed by validation
    dropped_sentence_ids: int = 0                                  # invented sentence numbers removed


def provision_listing(provisions: list[Provision]) -> str:
    """The shared, cacheable part of every reader prompt for a docket."""
    if not provisions:
        return "PROVISIONS\n(none available)"
    lines = [f"[P{p.number}] {p.section} {p.summary or p.text}".replace("  ", " ").strip() for p in provisions]
    return "PROVISIONS\n" + "\n".join(lines)


def split_parts(sentences: list[Sentence], limit: int = PART_CHARS) -> list[list[Sentence]]:
    """Consecutive runs of sentences, each at most limit characters long. Sentences are never split."""
    parts: list[list[Sentence]] = []
    for sentence in sentences:
        if parts and sentence.end - parts[-1][0].start <= limit:
            parts[-1].append(sentence)
        else:
            parts.append([sentence])
    return parts


def comment_block(comment: Comment, sentences: list[Sentence] | None = None, part: int = 1, of: int = 1) -> str:
    shown = comment.sentences if sentences is None else sentences
    body = "\n".join(f"[{s.idx}] {s.text}" for s in shown)
    block = f"<comment>\n{body}\n</comment>"
    if of == 1:
        return block
    return f"This is part {part} of {of} of one long comment. List only the claims made in this part.\n{block}"


def build_request(comment: Comment, provisions: list[Provision], model: str, strategy: str = "comment",
                  sentences: list[Sentence] | None = None, part: int = 1, of: int = 1) -> Request:
    if not provisions:
        strategy = "comment"  # nothing to go provision by provision through
    return Request(
        model=model,
        system=load_prompt(STRATEGIES[strategy]),
        context=provision_listing(provisions),
        user=comment_block(comment, sentences, part, of),
        schema=SCHEMA,
        purpose="reader",
        max_tokens=8000,
    )


def build_requests(docket: Docket, model: str, strategy: str = "comment") -> dict[str, list[Request]]:
    """comment_id -> one request per part, for every comment long enough to read.

    Most comments fit in one part. Their request is the same as before parts
    existed, so earlier results stay cached.
    """
    requests: dict[str, list[Request]] = {}
    for comment in docket.comments:
        if len(comment.text) < MIN_COMMENT_CHARS:
            continue
        parts = split_parts(comment.sentences)
        requests[comment.comment_id] = [
            build_request(comment, docket.provisions, model, strategy, sentences, number, len(parts))
            for number, sentences in enumerate(parts, start=1)
        ]
    return requests


def flatten(requests: dict[str, list[Request]]) -> list[Request]:
    return [request for parts in requests.values() for request in parts]


def parse_claims(data: dict, comment: Comment, provisions: list[Provision], model: str,
                 output: ReaderOutput, label: str | None = None,
                 shown: list[Sentence] | None = None, already: int = 0) -> list[Claim]:
    """Turn one response into claims, keeping only what checks out against the comment.

    label names the reader in claim IDs and found_by. It defaults to the model,
    and must be set when two readers share a model. shown is the part of the
    comment this call saw: a claim may only cite those sentences. already is
    the number of claims earlier parts produced, so claim numbers keep counting.
    """
    label = label or model
    shown = comment.sentences if shown is None else shown
    first, last = (shown[0].idx, shown[-1].idx) if shown else (1, 0)
    by_number = {p.number: p.provision_id for p in provisions}
    claims: list[Claim] = []
    for item in data.get("claims", []):
        raw_ids = [i for i in item.get("sentence_ids", []) if isinstance(i, int)]
        sentence_ids = sorted({i for i in raw_ids if first <= i <= last})
        output.dropped_sentence_ids += len(set(raw_ids)) - len(sentence_ids)
        text = (item.get("text") or "").strip()
        if not sentence_ids or not text:
            output.dropped_claims += 1
            continue
        claims.append(Claim(
            claim_id=f"{comment.comment_id}::{label}::{already + len(claims) + 1}",
            comment_id=comment.comment_id,
            docket_id=comment.docket_id,
            text=text,
            stance=item.get("stance", "unclear"),
            sentence_ids=sentence_ids,
            provision_ids=[by_number[n] for n in item.get("provision_numbers", []) if n in by_number],
            reader_model=model,
            found_by=[label],
        ))
    return claims


def collect(docket: Docket, model: str, requests: dict[str, list[Request]], results: dict[str, Result],
            label: str | None = None) -> ReaderOutput:
    """Match results back to comments and validate them.

    A long comment keeps the claims from every part that came back. If some of
    its parts failed it is listed under partial, if all did under failed.
    """
    output = ReaderOutput()
    for comment in docket.comments:
        parts = requests.get(comment.comment_id)
        if parts is None:
            output.skipped.append(comment.comment_id)
            continue
        claims: list[Claim] = []
        answered = 0
        for request, shown in zip(parts, split_parts(comment.sentences)):
            result = results.get(request.key)
            if result is None or not result.ok:
                continue
            answered += 1
            claims.extend(parse_claims(result.data, comment, docket.provisions, model, output, label,
                                       shown, already=len(claims)))
            output.groups.setdefault(comment.comment_id, result.data.get("commenter_group", "other"))
        if answered == 0:
            output.failed.append(comment.comment_id)
            continue
        if answered < len(parts):
            output.partial.append(comment.comment_id)
        output.claims[comment.comment_id] = claims
    return output
