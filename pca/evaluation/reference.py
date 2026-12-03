"""Reference A: what the agency itself says commenters raised.

A final rule's response-to-comments section is a human-written account of the
comments. We mark the sentences where the agency describes a comment and keep
them by sentence ID, so the reference text is the agency's own wording. An LLM
decides which sentences belong together and lists the distinct points in them.
Each point is one reference item, which keeps the unit of scoring atomic.
"""
from __future__ import annotations

from dataclasses import dataclass

from pca.llm import HAIKU, Request, Result
from pca.prompts import load_prompt
from pca.schemas import Docket, ReferenceClaim, RuleDocument, Sentence

MIN_RULE_CHARS = 5000      # shorter "rules" are corrections or notices with no comment discussion
CHUNK_CHARS = 45_000       # about 15,000 tokens per call
CHUNK_OVERLAP = 8          # sentences repeated between neighboring chunks
SCORED_ORIGINS = ("public", "unclear")  # peer-review and government points are not in the docket's comments

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "points": {"type": "array", "items": {"type": "string"}},
                    "commenters": {"type": "string"},
                    "origin": {"type": "string", "enum": ["public", "peer_review", "government", "unclear"]},
                    "comment_sentence_ids": {"type": "array", "items": {"type": "integer"}},
                    "response_sentence_ids": {"type": "array", "items": {"type": "integer"}},
                    "disposition": {
                        "type": "string",
                        "enum": ["accepted", "partly_accepted", "rejected", "noted", "unclear"],
                    },
                },
                "required": ["points", "commenters", "origin", "comment_sentence_ids",
                             "response_sentence_ids", "disposition"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


@dataclass
class Prepared:
    """One model call: a chunk of one final rule."""

    request: Request
    rule: RuleDocument
    first: int  # first and last sentence number shown in the chunk
    last: int


def eligible_rules(docket: Docket) -> list[RuleDocument]:
    return [rule for rule in docket.final_rules if len(rule.text) >= MIN_RULE_CHARS]


def chunk_sentences(sentences: list[Sentence], max_chars: int = CHUNK_CHARS,
                    overlap: int = CHUNK_OVERLAP) -> list[list[Sentence]]:
    """Split a rule into runs of whole sentences, each sharing a few sentences with the next."""
    chunks, start = [], 0
    while start < len(sentences):
        end, size = start, 0
        while end < len(sentences) and (end == start or size + len(sentences[end].text) <= max_chars):
            size += len(sentences[end].text)
            end += 1
        chunks.append(sentences[start:end])
        if end >= len(sentences):
            break
        start = max(end - overlap, start + 1)
    return chunks


def build_requests(docket: Docket, model: str = HAIKU) -> list[Prepared]:
    prepared = []
    for rule in eligible_rules(docket):
        for chunk in chunk_sentences(rule.sentences):
            listing = "\n".join(f"[{s.idx}] {s.text}" for s in chunk)
            request = Request(
                model=model,
                system=load_prompt("reference_extractor"),
                user=f"Rule: {rule.title or rule.document_id}\n\n<excerpt>\n{listing}\n</excerpt>",
                schema=SCHEMA,
                purpose="reference_a",
                max_tokens=16000,
            )
            prepared.append(Prepared(request, rule, chunk[0].idx, chunk[-1].idx))
    return prepared


def _valid_ids(ids, first: int, last: int) -> list[int]:
    return sorted({i for i in ids if isinstance(i, int) and first <= i <= last})


def parse_items(data: dict, first: int, last: int) -> list[dict]:
    """Keep items whose sentence numbers were really shown to the model."""
    kept = []
    for item in data.get("items", []):
        comment_ids = _valid_ids(item.get("comment_sentence_ids", []), first, last)
        points = [p.strip() for p in item.get("points", []) if isinstance(p, str) and p.strip()]
        if not comment_ids or not points:
            continue
        response_ids = [i for i in _valid_ids(item.get("response_sentence_ids", []), first, last)
                        if i not in comment_ids]
        kept.append({**item, "points": points, "comment_sentence_ids": comment_ids,
                     "response_sentence_ids": response_ids})
    return kept


def merge_items(items: list[dict]) -> list[dict]:
    """Drop items repeated across overlapping chunks. Two items are the same passage
    if they share at least half of their comment sentences."""
    merged: list[dict] = []
    for item in sorted(items, key=lambda i: (i["comment_sentence_ids"][0], -len(i["comment_sentence_ids"]))):
        ids = set(item["comment_sentence_ids"])
        duplicate = None
        for other in merged:
            other_ids = set(other["comment_sentence_ids"])
            if len(ids & other_ids) / min(len(ids), len(other_ids)) >= 0.5:
                duplicate = other
                break
        if duplicate is None:
            merged.append(item)
        else:  # keep the fuller reading of the passage
            if len(item["response_sentence_ids"]) > len(duplicate["response_sentence_ids"]):
                duplicate["response_sentence_ids"] = item["response_sentence_ids"]
            if len(item["points"]) > len(duplicate["points"]):
                duplicate["points"] = item["points"]
    return merged


def assemble(docket: Docket, prepared: list[Prepared], results: dict[str, Result]) -> tuple[list[ReferenceClaim], int]:
    """Turn model results into reference items. Returns the items and the number of failed chunks."""
    by_rule: dict[str, list[dict]] = {}
    rules = {p.rule.document_id: p.rule for p in prepared}
    failed = 0
    for entry in prepared:
        result = results.get(entry.request.key)
        if result is None or not result.ok:
            failed += 1
            continue
        by_rule.setdefault(entry.rule.document_id, []).extend(parse_items(result.data, entry.first, entry.last))

    claims: list[ReferenceClaim] = []
    for document_id, items in by_rule.items():
        rule = rules[document_id]
        text_of = {s.idx: s.text for s in rule.sentences}
        for number, item in enumerate(merge_items(items), start=1):
            # One reference item per point. Points from the same passage share its sentences.
            for part, point in enumerate(item["points"], start=1):
                claims.append(ReferenceClaim(
                    claim_id=f"{docket.docket_id}::A::{document_id}::{number}.{part}",
                    docket_id=docket.docket_id,
                    source="agency",
                    text=" ".join(text_of[i] for i in item["comment_sentence_ids"]),
                    document_id=document_id,
                    sentence_ids=item["comment_sentence_ids"],
                    response_sentence_ids=item["response_sentence_ids"],
                    summary=point,
                    commenters=item.get("commenters") or None,
                    origin=item.get("origin"),
                    disposition=item.get("disposition"),
                ))
    return claims, failed


def scored(claims: list[ReferenceClaim]) -> list[ReferenceClaim]:
    """The items used for recall: points the agency attributes to the public."""
    return [claim for claim in claims if claim.origin in SCORED_ORIGINS]
