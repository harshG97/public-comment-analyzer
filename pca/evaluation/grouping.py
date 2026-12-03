"""A free check on clustering, from judgments that already exist.

The match judge marked which claims make the same point as each reference
point. Two claims marked "same" for one reference point should share an
argument. Two claims marked "same" for different reference points, and never
for a common one, should usually not.

It is a rough check. Only shortlisted claims were judged, and the reference
splits some requests by the reason given, while an argument here groups
different reasons for the same request. So "kept apart" has a ceiling below
100%.
"""
from __future__ import annotations

from itertools import combinations


def pair_agreement(matches, argument_of: dict[str, str]) -> dict[str, int]:
    """Counts of claim pairs that should be together or apart, and how many the clustering got right.

    matches: judge.Match objects. argument_of: claim_id -> argument_id for the clustered claims.
    """
    same_sets = [sorted({c for c in m.same if c in argument_of}) for m in matches if m.judged]
    together = {pair for group in same_sets for pair in combinations(group, 2)}
    apart = set()
    for first, second in combinations(range(len(same_sets)), 2):
        for a in same_sets[first]:
            for b in same_sets[second]:
                pair = (a, b) if a < b else (b, a)
                if a != b and pair not in together:
                    apart.add(pair)
    return {
        "together": len(together),
        "together_kept": sum(argument_of[a] == argument_of[b] for a, b in together),
        "apart": len(apart),
        "apart_kept": sum(argument_of[a] != argument_of[b] for a, b in apart),
    }
