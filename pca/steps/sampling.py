"""Which comments to read in a docket too large to read in full, and how many comments each one stands for.

A docket is read in full when reading every comment with both readers is projected to cost at most
THRESHOLD_USD at batch prices. Every docket we evaluated is under that. Above it, the comments are
split into four parts, and only the last is sampled:

- form letters: groups of identical or near-identical comments (steps/forms.py). One copy of each is
  read by both readers and stands for the whole group. The group size is a count, not an estimate.
- comments with attachments, mostly letters from organisations: all read by both readers.
- long typed comments (over LONG_CHARS): all read by the Haiku reader, or a random long_sample of them
  when that is set (they make many claims each, and claims drive the cost of clustering).
- short typed comments, each written by one person: a random sample of SAMPLE_SIZE is read by the
  Haiku reader, and each stands for (all of them) / (the sample). Counts that include them are estimates.

The sample is drawn with a seed made from the docket ID, so the same docket gives the same plan,
and its reader calls are cached, on every run.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from pca.llm import HAIKU, SONNET
from pca.schemas import Argument, Docket
from pca.steps import forms, reader

THRESHOLD_USD = 3.0    # sample when reading every comment would cost more than this (batch, both readers)
SAMPLE_SIZE = 1000     # short typed comments read in a sampled docket: shares are within about 3 points
LONG_CHARS = 3000      # typed comments longer than this are read in full


@dataclass
class Weights:
    """comment_id -> how many comments it stands for. A comment that is not listed stands for itself."""

    weight: dict[str, float] = field(default_factory=dict)
    estimated: set[str] = field(default_factory=set)   # comments whose weight comes from the sample

    def of(self, comment_ids) -> float:
        return sum(self.weight.get(i, 1.0) for i in set(comment_ids))

    def is_estimate(self, comment_ids) -> bool:
        return any(i in self.estimated for i in comment_ids)


@dataclass
class Plan:
    docket_id: str
    sampled: bool
    projected_usd: float                     # reading every comment with both readers, batch
    read: list[str]                          # comments to read, in docket order
    sonnet: list[str]                        # of those, the ones the Sonnet reader also reads
    weights: Weights = field(default_factory=Weights)
    groups: dict[str, list[str]] = field(default_factory=dict)    # form letters: the copy read -> the whole group
    parts: dict[str, list[int]] = field(default_factory=dict)     # part -> [comments, comments read]

    def describe(self) -> str:
        """One line for the report's facts table."""
        if not self.sampled:
            return "Every comment"
        p = self.parts
        long_typed = (f"all {p['long typed'][0]:,} long typed comments" if p['long typed'][1] == p['long typed'][0]
                      else f"a random {p['long typed'][1]:,} of {p['long typed'][0]:,} long typed comments")
        return (f"All {p['attachments'][0]:,} comments with attachments; one copy of each of {p['form letters'][1]:,} "
                f"form letters ({p['form letters'][0]:,} comments); {long_typed}; "
                f"and a random {p['short typed'][1]:,} of {p['short typed'][0]:,} short typed comments. "
                "Numbers marked \"about\" are estimates from those samples")

    def save(self, path: str | Path) -> None:
        data = {"docket_id": self.docket_id, "sampled": self.sampled, "projected_usd": round(self.projected_usd, 4),
                "read": self.read, "sonnet": self.sonnet, "weight": self.weights.weight,
                "estimated": sorted(self.weights.estimated), "groups": self.groups, "parts": self.parts}
        Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Plan":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data["docket_id"], data["sampled"], data["projected_usd"], data["read"], data["sonnet"],
                   Weights(data["weight"], set(data["estimated"])), data["groups"], data["parts"])


def full_cost(docket: Docket) -> float:
    """Projected cost of reading every comment with both readers at batch prices, whether or not it is cached."""
    return sum(r.projected_cost(batch=True)
               for model in (HAIKU, SONNET) for r in reader.flatten(reader.build_requests(docket, model)))


def make_plan(docket: Docket, threshold: float = THRESHOLD_USD, sample_size: int = SAMPLE_SIZE,
              force: bool = False, seed: str = "", long_sample: int | None = None) -> Plan:
    """force: sample even under the threshold, to test sampling on a docket that was read in full.
    seed: added to the docket ID to seed the sample; leave empty except to test how much the sample matters."""
    projected = full_cost(docket)
    every = [c.comment_id for c in docket.comments]
    if projected <= threshold and not force:
        return Plan(docket.docket_id, False, projected, every, every)

    comments = docket.comments
    groups = forms.near_groups([c.text for c in comments])
    weight: dict[str, float] = {}
    letters: dict[str, list[str]] = {}
    attached, long_typed, pool = [], [], []
    for members in groups.members():
        first = comments[members[0]]
        if len(members) > 1:
            letters[first.comment_id] = [comments[i].comment_id for i in members]
            weight[first.comment_id] = float(len(members))
        elif any(s.kind == "attachment" for s in first.segments):
            attached.append(first.comment_id)
        elif len(first.text) > LONG_CHARS:
            long_typed.append(first.comment_id)
        else:
            pool.append(first.comment_id)
    rng = random.Random(f"{docket.docket_id}/{sample_size}{seed}")
    chosen = set(rng.sample(sorted(pool), min(sample_size, len(pool))))
    estimated = set()
    if chosen and len(chosen) < len(pool):
        for comment_id in chosen:
            weight[comment_id] = len(pool) / len(chosen)
        estimated = set(chosen)
    long_read = set(long_typed)
    if long_sample is not None and long_sample < len(long_typed):
        long_read = set(random.Random(f"{docket.docket_id}/long{long_sample}{seed}").sample(sorted(long_typed), long_sample))
        for comment_id in long_read:
            weight[comment_id] = len(long_typed) / len(long_read)
        estimated |= long_read
    to_read = set(letters) | set(attached) | long_read | chosen
    by_sonnet = set(letters) | set(attached)
    parts = {"form letters": [sum(len(m) for m in letters.values()), len(letters)],
             "attachments": [len(attached), len(attached)],
             "long typed": [len(long_typed), len(long_read)],
             "short typed": [len(pool), len(chosen)]}
    return Plan(docket.docket_id, True, projected,
                [i for i in every if i in to_read], [i for i in every if i in by_sonnet],
                Weights(weight, estimated), letters, parts)


def subset(docket: Docket, comment_ids) -> Docket:
    """The docket with only these comments."""
    keep = set(comment_ids)
    return docket.model_copy(update={"comments": [c for c in docket.comments if c.comment_id in keep]})


def apply(arguments: list[Argument], weights: Weights, group_of: dict[str, str] | None = None) -> None:
    """Give every argument and point the number of comments it stands for. group_of: comment_id -> kind of commenter."""
    for argument in arguments:
        argument.weight = weights.of(argument.comment_ids)
        argument.estimated = weights.is_estimate(argument.comment_ids)
        if group_of is not None:
            counts: dict[str, float] = {}
            for comment_id in set(argument.comment_ids):
                kind = group_of.get(comment_id, "other")
                counts[kind] = counts.get(kind, 0.0) + weights.weight.get(comment_id, 1.0)
            argument.counts_by_group = {kind: round(n) for kind, n in counts.items()}
        for point in argument.points:
            point.weight = weights.of(point.comment_ids)
            point.estimated = weights.is_estimate(point.comment_ids)


def rounded(n: float) -> int:
    """An estimate rounded to two significant figures: 16,232 -> 16,000; 238 -> 240; 37.4 -> 37."""
    if n < 100:
        return int(round(n))
    digits = len(str(int(n))) - 2
    return int(round(n, -digits))


def count(n: float, estimated: bool, noun: str = "comment") -> str:
    """'3 comments', '1 comment', or 'about 16,000 comments'."""
    if estimated:
        return f"about {rounded(n):,} {noun}s"
    n = int(round(n))
    return f"{n:,} {noun}{'' if n == 1 else 's'}"
