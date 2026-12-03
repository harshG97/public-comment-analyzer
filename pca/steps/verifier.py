"""Verifier: check each claim against the sentences it cites, in a clean context.

The verifier never sees the reader's prompt, the provisions, or the rest of
the comment. It gets the rule's title, the cited sentences with a little
surrounding text, and the claims. For each claim it says whether the commenter
said it and whether the right sentences are cited. It also gives its own
reading of the stance, without being shown the reader's.

Four labels. A first version had three, with one "partial" label for anything
between supported and unsupported. On the dev set a quarter of all claims got
it and two verifier models agreed on few of them, because it mixed three
things: a claim naming the rule the commenter only calls "the plan" (fine), a
claim whose evidence sits in the next sentence (a citation slip), and a claim
that reports something the commenter did not say (the one that matters).

A recall score rewards writing more claims. This step is the counterweight: it
measures how many of the claims hold up against their own evidence.

Claims from one comment are checked together, a few at a time, so the cost is
about one small call per comment and not one per claim.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pca.llm import SONNET, Request, Result
from pca.prompts import load_prompt
from pca.schemas import Claim, Comment, Docket, Sentence, Verdict

GROUP = 20    # most claims checked in one call
CONTEXT = 1   # neighbouring sentences shown on each side of a cited one
LABELS = ["supported", "citation", "overstated", "unsupported"]
STATUS = {"supported": "verified", "citation": "partial", "overstated": "partial", "unsupported": "rejected"}

SCHEMA = {
    "type": "object",
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "integer"},
                    "label": {"type": "string", "enum": LABELS},
                    "stance": {"type": "string", "enum": ["support", "oppose", "modify", "unclear"]},
                    "reason": {"type": "string"},
                },
                "required": ["claim", "label", "stance", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["verdicts"],
    "additionalProperties": False,
}


@dataclass
class VerifierOutput:
    verdicts: dict[str, Verdict] = field(default_factory=dict)  # claim_id -> verdict
    missing: list[str] = field(default_factory=list)            # claims with no verdict (failed call or skipped by the model)


def groups(claims: list[Claim], size: int = GROUP) -> list[list[Claim]]:
    """Claims in the order of the sentences they cite, cut into groups, so each call shows one stretch of text."""
    ordered = sorted(claims, key=lambda c: (min(c.sentence_ids), c.claim_id))
    return [ordered[i:i + size] for i in range(0, len(ordered), size)]


def shown_sentences(comment: Comment, claims: list[Claim], context: int = CONTEXT) -> list[Sentence]:
    """The cited sentences plus a few neighbours, in order."""
    wanted: set[int] = set()
    for claim in claims:
        for idx in claim.sentence_ids:
            wanted.update(range(idx - context, idx + context + 1))
    return [s for s in comment.sentences if s.idx in wanted]


def sentence_block(sentences: list[Sentence]) -> str:
    lines, previous = [], None
    for sentence in sentences:
        if previous is not None and sentence.idx != previous + 1:
            lines.append("...")  # text left out between two stretches
        lines.append(f"[{sentence.idx}] {sentence.text}")
        previous = sentence.idx
    return "<sentences>\n" + "\n".join(lines) + "\n</sentences>"


def rule_name(docket: Docket) -> str:
    return " ".join(f"{docket.title or ''} ({docket.agency})".split()) if docket.title else ""


def build_request(comment: Comment, claims: list[Claim], model: str = SONNET, rule: str = "",
                  prompt: str = "verifier", model_defaults: bool = False) -> Request:
    """rule is the proposed rule's title. It lets the verifier accept a claim that names what the commenter calls "this rule".

    prompt and model_defaults exist so that verifier variants can be compared against hand labels.
    """
    listing = "\n".join(
        f"[{number}] {claim.text} (cites {', '.join(str(i) for i in claim.sentence_ids)})"
        for number, claim in enumerate(claims, start=1)
    )
    header = f"RULE: {rule}\n\n" if rule else ""
    return Request(
        model=model,
        system=load_prompt(prompt),
        user=f"{header}{sentence_block(shown_sentences(comment, claims))}\n\nCLAIMS\n{listing}",
        schema=SCHEMA,
        purpose="verifier",
        max_tokens=6000,
        expected_output_tokens=40 * len(claims),
        model_defaults=model_defaults,
    )


def build_requests(docket: Docket, claims: list[Claim], model: str = SONNET) -> list[tuple[Request, list[Claim]]]:
    """One (request, claims) pair per group of claims from the same comment. A claim is checked once."""
    by_comment: dict[str, dict[str, Claim]] = {}
    for claim in claims:
        by_comment.setdefault(claim.comment_id, {}).setdefault(claim.claim_id, claim)
    rule = rule_name(docket)
    prepared = []
    for comment in docket.comments:
        for group in groups(list(by_comment.get(comment.comment_id, {}).values())):
            prepared.append((build_request(comment, group, model, rule), group))
    return prepared


def collect(prepared: list[tuple[Request, list[Claim]]], results: dict[str, Result]) -> VerifierOutput:
    output = VerifierOutput()
    for request, claims in prepared:
        result = results.get(request.key)
        answered: dict[int, dict] = {}
        if result is not None and result.ok:
            for item in result.data.get("verdicts", []):
                number = item.get("claim")
                if isinstance(number, int) and 1 <= number <= len(claims) and item.get("label") in STATUS:
                    answered.setdefault(number, item)  # the first verdict for a claim stands
        for number, claim in enumerate(claims, start=1):
            item = answered.get(number)
            if item is None:
                output.missing.append(claim.claim_id)
                continue
            output.verdicts[claim.claim_id] = Verdict(claim_id=claim.claim_id, label=item["label"],
                                                      stance=item.get("stance"), reason=(item.get("reason") or "").strip())
    return output


def apply(claims: list[Claim], verdicts: dict[str, Verdict]) -> list[Claim]:
    """The same claims with their status set from the verdicts. A claim with no verdict is 'unverified'."""
    return [
        claim.model_copy(update={"status": STATUS[verdicts[claim.claim_id].label] if claim.claim_id in verdicts else "unverified"})
        for claim in claims
    ]
