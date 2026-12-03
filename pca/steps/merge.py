"""Merge two readers' claims for a comment, and record where they differ.

Both readers cite sentence numbers from the same comment, so their claims can
be compared in code, with no model call.

What is kept: every claim from the primary reader, plus every claim from the
secondary reader that cites a different set of sentences. Only exact-evidence
duplicates are removed. Near-duplicates are left for the clustering step,
whose job is to group equivalent claims into arguments. (An earlier version
replaced a coarse claim with the other reader's finer ones. On the dev set
that lost matches, so the merge now never drops a primary claim.)

What is measured: two claims are "linked" when one's sentences are mostly
contained in the other's. Linked claims are content both readers saw. Unlinked
claims are content only one reader found, which is the disagreement signal.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pca.schemas import Claim

LINK_THRESHOLD = 0.5  # share of the smaller claim's sentences that the other claim also cites


@dataclass
class MergeResult:
    claims: list[Claim] = field(default_factory=list)
    shared: int = 0            # kept claims whose evidence both readers cited
    only_primary: int = 0      # kept claims on sentences the secondary reader did not cite
    only_secondary: int = 0
    duplicates_removed: int = 0
    stance_conflicts: list[tuple[str, str]] = field(default_factory=list)   # support vs oppose
    stance_differences: int = 0                                             # any other stance mismatch

    @property
    def disagreement(self) -> float:
        """Share of kept claims the readers did not agree on. 0 means full agreement."""
        total = len(self.claims)
        return 0.0 if total == 0 else (self.only_primary + self.only_secondary + len(self.stance_conflicts)) / total


def containment(a: Claim, b: Claim) -> float:
    x, y = set(a.sentence_ids), set(b.sentence_ids)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def _partner(claim: Claim, others: list[Claim]) -> Claim | None:
    """The other reader's claim that best covers the same sentences, if any."""
    best = max(others, key=lambda o: (containment(claim, o), -abs(len(o.sentence_ids) - len(claim.sentence_ids))),
               default=None)
    return best if best is not None and containment(claim, best) >= LINK_THRESHOLD else None


def merge_claims(primary: list[Claim], secondary: list[Claim]) -> MergeResult:
    """Union of two readers' claims for one comment. primary is the stronger reader."""
    result = MergeResult()
    primary_evidence = {tuple(c.sentence_ids) for c in primary}

    for claim in primary:
        partner = _partner(claim, secondary)
        if partner is None:
            result.claims.append(claim)
            result.only_primary += 1
            continue
        result.claims.append(claim.model_copy(update={
            "found_by": list(dict.fromkeys(claim.found_by + partner.found_by)),
            "provision_ids": list(dict.fromkeys(claim.provision_ids + partner.provision_ids)),
        }))
        result.shared += 1
        if claim.stance != partner.stance:
            if {claim.stance, partner.stance} == {"support", "oppose"}:
                result.stance_conflicts.append((claim.claim_id, partner.claim_id))
            else:
                result.stance_differences += 1

    for claim in secondary:
        if tuple(claim.sentence_ids) in primary_evidence:
            result.duplicates_removed += 1  # same evidence as a primary claim; the primary's wording is kept
            continue
        partner = _partner(claim, primary)
        if partner is None:
            result.claims.append(claim)
            result.only_secondary += 1
        else:
            result.claims.append(claim.model_copy(update={
                "found_by": list(dict.fromkeys(partner.found_by + claim.found_by))}))
            result.shared += 1
    return result
