"""Find form letters: comments that are the same text, or nearly the same.

Two comments are near-identical when they share at least a given share of their five-word phrases
(Jaccard similarity), for example one letter sent by many people with their own name added.
Candidates are found with a one-permutation MinHash and banding, then checked with the exact
similarity, so the approximation can only miss a pair, never join one that is not similar enough.
Identical texts (after lowercasing and dropping punctuation) are joined first and hashed once.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict

SHINGLE = 5      # words per phrase
HASHES = 64      # signature length
BANDS = 16       # 16 bands of 4 rows: pairs above about 0.6 similarity become candidates
SIMILAR = 0.8    # default similarity for "near-identical"
_WORD = re.compile(r"[a-z0-9]+")
_EMPTY = 1 << 64


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _hash(text: str) -> int:
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "big")


def shingles(tokens: list[str]) -> set[int]:
    if len(tokens) < SHINGLE:
        return {_hash(" ".join(tokens))} if tokens else set()
    return {_hash(" ".join(tokens[i:i + SHINGLE])) for i in range(len(tokens) - SHINGLE + 1)}


def signature(phrases: set[int]) -> tuple[int, ...]:
    """One-permutation MinHash: each phrase hash falls in one of HASHES bins, and a bin keeps its smallest value."""
    bins = [_EMPTY] * HASHES
    for p in phrases:
        b, v = p % HASHES, p // HASHES
        if v < bins[b]:
            bins[b] = v
    return tuple(bins)


class Groups:
    """Union-find over indices. Every group's root is its lowest index."""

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

    def members(self) -> list[list[int]]:
        """Every group as a sorted list of indices, in the order of their first member."""
        grouped: dict[int, list[int]] = defaultdict(list)
        for i in range(len(self.parent)):
            grouped[self.find(i)].append(i)
        return [grouped[root] for root in sorted(grouped)]


def near_groups(texts: list[str], threshold: float = SIMILAR) -> Groups:
    groups = Groups(len(texts))
    first_of: dict[str, int] = {}
    for i, text in enumerate(texts):
        key = " ".join(words(text))
        if key in first_of:
            groups.join(first_of[key], i)
        else:
            first_of[key] = i
    unique = set(first_of.values())
    phrases = [shingles(words(t)) if i in unique else set() for i, t in enumerate(texts)]
    rows = HASHES // BANDS
    buckets: dict[tuple, list[int]] = defaultdict(list)
    for i, p in enumerate(phrases):
        if not p:
            continue
        sig = signature(p)
        for band in range(BANDS):
            buckets[(band, sig[band * rows:(band + 1) * rows])].append(i)
    checked = set()
    for members in buckets.values():
        first = members[0]
        for other in members[1:]:  # comparing with the first member is enough to chain a group together
            if (first, other) in checked or groups.find(first) == groups.find(other):
                continue
            checked.add((first, other))
            a, b = phrases[first], phrases[other]
            if len(a & b) / len(a | b) >= threshold:
                groups.join(first, other)
    return groups
