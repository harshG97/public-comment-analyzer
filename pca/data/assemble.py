"""Put the pieces of a docket together: text from Mirrulations, labels from DOCKET."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from pca.data.docket_labels import attach_labels, load_provisions, read_features
from pca.data.mirrulations import MirrulationsStore
from pca.schemas import Docket

MIRROR = "data/mirrulations"
PROVISIONS = "data/docket/benchmark/proposed_rule_provisions_558.jsonl"
FEATURES = "data/labels/features_pool.jsonl"
# How much of one comment is loaded, at 4 characters per token: 160,000 characters,
# which the readers go through in five or six parts (pca/steps/reader.py). The commenter's
# own letter is loaded before exhibits (pca/data/mirrulations.py), so the cut falls
# on exhibits. This is a budget guard, not a limit of the method.
READ_MAX_TOKENS = 40_000


@lru_cache(maxsize=1)
def _provisions() -> dict:
    return load_provisions(PROVISIONS) if Path(PROVISIONS).exists() else {}


@lru_cache(maxsize=1)
def _features() -> dict:
    return read_features(FEATURES) if Path(FEATURES).exists() else {}


def load_labelled_docket(docket_id: str, max_tokens_per_comment: int | None = READ_MAX_TOKENS) -> Docket:
    """A docket for evaluation: comments and rules from the mirror, provisions and commenter labels from DOCKET."""
    docket = MirrulationsStore(MIRROR).load_docket(docket_id, max_tokens_per_comment)
    docket.provisions = _provisions().get(docket_id, [])
    attach_labels(docket, _features())
    return docket


def fill_commenter_groups(docket: Docket, path: str | Path) -> int:
    """Give comments that DOCKET has no label for the kind of commenter the readers judged.

    path: a JSON file of comment_id -> commenter group, written by scripts/run_docket.py. DOCKET's labels win where
    they exist, so dockets from the evaluation are unchanged. Returns how many comments were filled.
    """
    path = Path(path)
    if not path.exists():
        return 0
    groups = json.loads(path.read_text(encoding="utf-8"))
    filled = 0
    for comment in docket.comments:
        if comment.commenter_group is None and comment.comment_id in groups:
            comment.commenter_group = groups[comment.comment_id]
            filled += 1
    return filled
