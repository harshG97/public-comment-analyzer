"""The single-agent baseline: one call that reads the whole docket.

Two versions. The "full" one is given exactly the text the readers get, so the
only difference from the pipeline is one call against many. It is the fair
comparison, and it stops being possible once a docket outgrows one prompt. The
capped one cuts every comment to its first SINGLE_CALL_MAX_TOKENS, which is how
the baseline ran before the readers learned to read long comments in parts.
"""
from __future__ import annotations

from pca.llm import OPUS, SONNET, Request, Result
from pca.prompts import load_prompt
from pca.schemas import Claim, Docket
from pca.steps.reader import MIN_COMMENT_CHARS, provision_listing
from pca.text import cap_sentences

SINGLE_CALL = "single_call"
SINGLE_CALL_MAX_TOKENS = 8000  # per comment, at 4 characters per token
# Room for the answer. A big docket needs more, or the list of claims is cut off
# mid-way and the whole call is lost. The larger setting needs batch mode.
OUTPUT_TOKENS, BIG_OUTPUT_TOKENS, BIG_PROMPT_CHARS = 48_000, 120_000, 500_000

# label -> (model, run at the model's default effort and thinking, tokens kept per comment or None for all)
VARIANTS = {
    "single sonnet full": (SONNET, True, None),                     # same text as the readers
    "single sonnet low": (SONNET, False, SINGLE_CALL_MAX_TOKENS),   # the readers' effort setting
    "single sonnet": (SONNET, True, SINGLE_CALL_MAX_TOKENS),        # Sonnet at its default effort
    "single opus": (OPUS, True, SINGLE_CALL_MAX_TOKENS),            # the strongest model in one call
}

SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "comment": {"type": "integer"},
                    "text": {"type": "string"},
                    "stance": {"type": "string", "enum": ["support", "oppose", "modify", "unclear"]},
                    "sentence_ids": {"type": "array", "items": {"type": "integer"}},
                    "provision_numbers": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["comment", "text", "stance", "sentence_ids", "provision_numbers"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["claims"],
    "additionalProperties": False,
}


def _readable(docket: Docket):
    return [c for c in docket.comments if len(c.text) >= MIN_COMMENT_CHARS]


def build_request(docket: Docket, model: str = SONNET, model_defaults: bool = False,
                  max_tokens_per_comment: int | None = SINGLE_CALL_MAX_TOKENS) -> Request:
    blocks = []
    for number, comment in enumerate(_readable(docket), start=1):
        sentences = "\n".join(f"[{s.idx}] {s.text}" for s in cap_sentences(comment.sentences, max_tokens_per_comment))
        blocks.append(f'<comment number="{number}">\n{sentences}\n</comment>')
    user = "\n\n".join(blocks)
    return Request(
        model=model,
        system=load_prompt("single_call"),
        context=provision_listing(docket.provisions),
        user=user,
        schema=SCHEMA,
        purpose="single_call",
        max_tokens=BIG_OUTPUT_TOKENS if len(user) > BIG_PROMPT_CHARS else OUTPUT_TOKENS,
        model_defaults=model_defaults,
        expected_output_tokens=3000 + 200 * len(blocks),
    )


def collect(docket: Docket, result: Result | None, label: str = SINGLE_CALL,
            max_tokens_per_comment: int | None = SINGLE_CALL_MAX_TOKENS) -> tuple[list[Claim], int]:
    """Validated claims from the single call, and the number of claims dropped.

    max_tokens_per_comment must be the value the request was built with: a
    claim may only cite sentences the call was shown.
    """
    if result is None or not result.ok:
        return [], 0
    comments = _readable(docket)
    by_number = {p.number: p.provision_id for p in docket.provisions}
    claims, dropped = [], 0
    for item in result.data.get("claims", []):
        number = item.get("comment")
        if not isinstance(number, int) or not 1 <= number <= len(comments):
            dropped += 1
            continue
        comment = comments[number - 1]
        sentence_ids = sorted({i for i in item.get("sentence_ids", [])
                               if isinstance(i, int)
                               and 1 <= i <= len(cap_sentences(comment.sentences, max_tokens_per_comment))})
        text = (item.get("text") or "").strip()
        if not sentence_ids or not text:
            dropped += 1
            continue
        claims.append(Claim(
            claim_id=f"{comment.comment_id}::{label.replace(' ', '_')}::{len(claims) + 1}",
            comment_id=comment.comment_id,
            docket_id=docket.docket_id,
            text=text,
            stance=item.get("stance", "unclear"),
            sentence_ids=sentence_ids,
            provision_ids=[by_number[n] for n in item.get("provision_numbers", []) if n in by_number],
            reader_model=label,
            found_by=[label],
        ))
    return claims, dropped
