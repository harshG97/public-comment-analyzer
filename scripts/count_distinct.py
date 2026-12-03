"""How many distinct texts are in a docket, and what reading only those would cost.

Large dockets are often mostly form letters: many people send the same text, sometimes with their
name or a sentence of their own added. Reading each distinct text once and counting its copies is
the only way such a docket fits the budget. This script measures how much that would save. It calls
no model.

Two levels:
- identical: the same text after lowercasing and collapsing spaces and punctuation.
- near-identical: texts that share at least --similar of their five-word phrases (Jaccard similarity,
  found with MinHash), such as one letter with different names or a line added.

Usage, from the project root (download the docket first, for example with scripts/run_docket.py --dry-run):

    python scripts/count_distinct.py ICEB-2026-0100
    python scripts/count_distinct.py ICEB-2026-0100 ICEB-2025-0001 --similar 0.8
"""
import argparse
import hashlib
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.llm import HAIKU, SONNET, Request  # noqa: E402
from pca.steps import reader  # noqa: E402

SHINGLE = 5      # words per phrase
HASHES = 64      # MinHash signature length
BANDS = 16       # 16 bands of 4 rows: pairs above about 0.6 similarity become candidates
_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _hash(text: str) -> int:
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "big")


def shingles(tokens: list[str]) -> set[int]:
    if len(tokens) < SHINGLE:
        return {_hash(" ".join(tokens))} if tokens else set()
    return {_hash(" ".join(tokens[i:i + SHINGLE])) for i in range(len(tokens) - SHINGLE + 1)}


_EMPTY = 1 << 64


def signature(phrases: set[int]) -> tuple[int, ...]:
    """One-permutation MinHash: each phrase hash falls in one of HASHES bins, and a bin keeps its smallest value.

    One pass over the phrases, so a docket of tens of thousands of comments takes seconds, not minutes.
    Candidates it finds are checked with the exact similarity, so an approximate signature costs nothing in accuracy.
    """
    bins = [_EMPTY] * HASHES
    for p in phrases:
        b = p % HASHES
        v = p // HASHES
        if v < bins[b]:
            bins[b] = v
    return tuple(bins)


class Groups:
    """Union-find over comment indices."""

    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, a: int, b: int) -> None:
        a, b = self.find(a), self.find(b)
        if a != b:
            self.parent[max(a, b)] = min(a, b)


def near_groups(texts: list[str], threshold: float) -> Groups:
    groups = Groups(len(texts))
    # identical texts are joined first, and only one of each is hashed
    first_of: dict[str, int] = {}
    for i, text in enumerate(texts):
        key = " ".join(words(text))
        if key in first_of:
            groups.join(first_of[key], i)
        else:
            first_of[key] = i
    unique = set(first_of.values())
    phrases = [shingles(words(t)) if i in unique else set() for i, t in enumerate(texts)]
    signatures = [signature(p) if p else None for p in phrases]
    rows = HASHES // BANDS
    buckets: dict[tuple, list[int]] = defaultdict(list)
    for i, sig in enumerate(signatures):
        if sig is None:
            continue
        for band in range(BANDS):
            buckets[(band, sig[band * rows:(band + 1) * rows])].append(i)
    checked = set()
    for members in buckets.values():
        if len(members) < 2:
            continue
        first = members[0]
        for other in members[1:]:  # comparing to the first member is enough to chain a group together
            pair = (first, other)
            if pair in checked or groups.find(first) == groups.find(other):
                continue
            checked.add(pair)
            a, b = phrases[first], phrases[other]
            if len(a & b) / len(a | b) >= threshold:
                groups.join(first, other)
    return groups


def reading_cost(docket, comment_ids: set[str], batch: bool) -> float:
    """Projected cost of both readers on these comments only, from the same requests the pipeline builds."""
    subset = docket.model_copy(update={"comments": [c for c in docket.comments if c.comment_id in comment_ids]})
    requests: list[Request] = []
    for model in (HAIKU, SONNET):
        requests += reader.flatten(reader.build_requests(subset, model))
    return sum(r.projected_cost(batch=batch) for r in requests)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dockets", nargs="+")
    parser.add_argument("--similar", type=float, default=0.8, help="Jaccard similarity of five-word phrases for near-identical")
    parser.add_argument("--show", type=int, default=8, help="how many of the largest groups to list")
    args = parser.parse_args()

    for d in args.dockets:
        docket = load_labelled_docket(d)
        comments = docket.comments
        if not comments:
            print(f"{d}: no comments on disk. Download it first.")
            continue
        texts = [c.text for c in comments]
        exact = Counter(" ".join(words(t)) for t in texts)
        groups = near_groups(texts, args.similar)
        members: dict[int, list[int]] = defaultdict(list)
        for i in range(len(comments)):
            members[groups.find(i)].append(i)
        ordered = sorted(members.values(), key=len, reverse=True)
        keep = {comments[group[0]].comment_id for group in ordered}  # one comment read per group
        in_groups = sum(len(g) for g in ordered if len(g) > 1)

        print(f"\n{d}: {docket.title or ''}")
        print(f"  comments on disk: {len(comments)}, plus {len(docket.unreadable_comments)} with no readable text")
        print(f"  distinct after normalising spaces and case: {len(exact)}")
        print(f"  groups of near-identical texts (similarity {args.similar}): {len(ordered)}, "
              f"of which {sum(len(g) > 1 for g in ordered)} have copies ({in_groups} comments are in them)")
        print(f"  reading cost, every comment:        ${reading_cost(docket, {c.comment_id for c in comments}, True):7.2f} batch, "
              f"${reading_cost(docket, {c.comment_id for c in comments}, False):7.2f} live")
        print(f"  reading cost, one text per group:   ${reading_cost(docket, keep, True):7.2f} batch, "
              f"${reading_cost(docket, keep, False):7.2f} live")
        print(f"  largest groups (comments, first words of one of them):")
        for group in ordered[:args.show]:
            sample = " ".join(comments[group[0]].text.split())[:110]
            print(f"    {len(group):6}  {sample}")


if __name__ == "__main__":
    main()
