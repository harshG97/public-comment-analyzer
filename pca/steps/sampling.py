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

With strata, the sample is stratified: the comments in each sampled part are grouped by embedding (pca/embed.py)
and the sample is shared out over the groups in proportion to their size, at least one comment each. A view held
by a small group of commenters is then less likely to be missed. Each comment read stands for its own group.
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
        # summed in a fixed order: a set's order changes from run to run, and so would the last digits of the sum,
        # and with them the order of two nearly tied arguments in what the writer is shown
        return sum(self.weight.get(i, 1.0) for i in sorted(set(comment_ids)))

    def is_estimate(self, comment_ids) -> bool:
        return any(i in self.estimated for i in comment_ids)

    def spread(self, comment_ids) -> float:
        """Standard error of of(comment_ids): each sampled comment of weight w adds w(w - 1) to the variance. With a
        random sample of k comments that stand for w each, that is about w * sqrt(k); comments read in full add none."""
        return sum(self.weight[i] * (self.weight[i] - 1) for i in sorted(set(comment_ids)) if i in self.estimated) ** 0.5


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
    strata: int = 0                                               # groups the samples were spread over; 0: simple random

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
                + (f"Each sample is spread over {self.strata} groups of similar comments. " if self.strata else "")
                + "Numbers marked \"about\" are estimates from those samples")

    def save(self, path: str | Path) -> None:
        data = {"docket_id": self.docket_id, "sampled": self.sampled, "projected_usd": round(self.projected_usd, 4),
                "read": self.read, "sonnet": self.sonnet, "weight": self.weights.weight,
                "estimated": sorted(self.weights.estimated), "groups": self.groups, "parts": self.parts,
                "strata": self.strata}
        Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Plan":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data["docket_id"], data["sampled"], data["projected_usd"], data["read"], data["sonnet"],
                   Weights(data["weight"], set(data["estimated"])), data["groups"], data["parts"], data.get("strata", 0))


def full_cost(docket: Docket) -> float:
    """Projected cost of reading every comment with both readers at batch prices, whether or not it is cached."""
    return sum(r.projected_cost(batch=True)
               for model in (HAIKU, SONNET) for r in reader.flatten(reader.build_requests(docket, model)))


def allocate(sizes: list[int], n: int) -> list[int]:
    """Share n draws over groups in proportion to their sizes: at least one each when n allows, never more than a
    group holds, and exactly n in all (or every comment, when n is larger than that)."""
    total = sum(sizes)
    if n >= total:
        return list(sizes)
    floor = 1 if n >= len(sizes) else 0
    quota = [n * s / total for s in sizes]
    counts = [min(s, max(floor, int(q))) for s, q in zip(sizes, quota)]
    while sum(counts) > n:  # the minimum of one each can overshoot: take from the groups furthest above their quota
        j = max((i for i in range(len(sizes)) if counts[i] > floor), key=lambda i: counts[i] - quota[i])
        counts[j] -= 1
    while sum(counts) < n:  # hand out the rest by largest remainder
        j = max((i for i in range(len(sizes)) if counts[i] < sizes[i]), key=lambda i: quota[i] - counts[i])
        counts[j] += 1
    return counts


def draw(ids: list[str], n: int, seed: str, labels: list[int] | None = None) -> dict[str, float]:
    """A random n of ids, each with the number of comments it stands for. labels: a group for each id, to stratify."""
    ids = sorted(ids)
    if n >= len(ids):
        return {i: 1.0 for i in ids}
    rng = random.Random(seed)
    if labels is None:
        return {i: len(ids) / n for i in rng.sample(ids, n)}
    by_group: dict[int, list[str]] = {}
    for i, label in zip(ids, labels):
        by_group.setdefault(label, []).append(i)
    order = sorted(by_group)
    counts = allocate([len(by_group[g]) for g in order], n)
    chosen: dict[str, float] = {}
    for group, k in zip(order, counts):
        members = by_group[group]
        for i in rng.sample(members, k):
            chosen[i] = len(members) / k
    return chosen


@dataclass
class Parts:
    letters: dict[str, list[str]]    # form letters: the copy read -> the whole group
    attached: list[str]
    long_typed: list[str]
    short_typed: list[str]


def parts_of(docket: Docket) -> Parts:
    """The docket's comments in the four parts a sampled docket is split into (see the top of this file)."""
    comments = docket.comments
    split = Parts({}, [], [], [])
    for members in forms.near_groups([c.text for c in comments]).members():
        first = comments[members[0]]
        if len(members) > 1:
            split.letters[first.comment_id] = [comments[i].comment_id for i in members]
        elif any(s.kind == "attachment" for s in first.segments):
            split.attached.append(first.comment_id)
        elif len(first.text) > LONG_CHARS:
            split.long_typed.append(first.comment_id)
        else:
            split.short_typed.append(first.comment_id)
    return split


def make_plan(docket: Docket, threshold: float = THRESHOLD_USD, sample_size: int = SAMPLE_SIZE,
              force: bool = False, seed: str = "", long_sample: int | None = None,
              strata: int = 0, embedder=None) -> Plan:
    """force: sample even under the threshold, to test sampling on a docket that was read in full.
    seed: added to the docket ID to seed the sample; leave empty except to test how much the sample matters."""
    projected = full_cost(docket)
    every = [c.comment_id for c in docket.comments]
    if projected <= threshold and not force:
        return Plan(docket.docket_id, False, projected, every, every)

    comments = docket.comments
    split = parts_of(docket)
    letters, attached, long_typed, pool = split.letters, split.attached, split.long_typed, split.short_typed
    weight: dict[str, float] = {copy: float(len(members)) for copy, members in letters.items()}
    text_of = {c.comment_id: c.text for c in comments}

    def groups_of(ids: list[str], n: int, name: str) -> list[int] | None:
        """Embedding groups for the ids, in sorted order, when the docket is stratified and a sample is drawn."""
        if not strata or n >= len(ids):
            return None
        from pca.embed import Embedder, kmeans
        vectors = (embedder or Embedder()).embed([text_of[i] for i in sorted(ids)])
        return kmeans(vectors, strata, f"{docket.docket_id}/{name}{strata}{seed}")

    estimated = set()
    drawn = draw(pool, sample_size, f"{docket.docket_id}/{sample_size}{seed}", groups_of(pool, sample_size, "short"))
    chosen = set(drawn)
    if len(chosen) < len(pool):
        weight.update(drawn)
        estimated |= chosen
    long_read = set(long_typed)
    if long_sample is not None and long_sample < len(long_typed):
        drawn = draw(long_typed, long_sample, f"{docket.docket_id}/long{long_sample}{seed}",
                     groups_of(long_typed, long_sample, "long"))
        long_read = set(drawn)
        weight.update(drawn)
        estimated |= long_read
    to_read = set(letters) | set(attached) | long_read | chosen
    by_sonnet = set(letters) | set(attached)
    parts = {"form letters": [sum(len(m) for m in letters.values()), len(letters)],
             "attachments": [len(attached), len(attached)],
             "long typed": [len(long_typed), len(long_read)],
             "short typed": [len(pool), len(chosen)]}
    return Plan(docket.docket_id, True, projected,
                [i for i in every if i in to_read], [i for i in every if i in by_sonnet],
                Weights(weight, estimated), letters, parts, strata if estimated else 0)


def subset(docket: Docket, comment_ids) -> Docket:
    """The docket with only these comments."""
    keep = set(comment_ids)
    return docket.model_copy(update={"comments": [c for c in docket.comments if c.comment_id in keep]})


def apply(arguments: list[Argument], weights: Weights, group_of: dict[str, str] | None = None) -> None:
    """Give every argument and point the number of comments it stands for. group_of: comment_id -> kind of commenter."""
    for argument in arguments:
        argument.weight = weights.of(argument.comment_ids)
        argument.estimated = weights.is_estimate(argument.comment_ids)
        argument.spread = weights.spread(argument.comment_ids)
        if group_of is not None:
            counts: dict[str, float] = {}
            for comment_id in sorted(set(argument.comment_ids)):
                kind = group_of.get(comment_id, "other")
                counts[kind] = counts.get(kind, 0.0) + weights.weight.get(comment_id, 1.0)
            argument.counts_by_group = {kind: round(n) for kind, n in counts.items()}
        for point in argument.points:
            point.weight = weights.of(point.comment_ids)
            point.estimated = weights.is_estimate(point.comment_ids)
            point.spread = weights.spread(point.comment_ids)


def rounded(n: float) -> int:
    """An estimate rounded to two significant figures: 16,232 -> 16,000; 238 -> 240; 37.4 -> 37."""
    if n < 100:
        return int(round(n))
    digits = len(str(int(n))) - 2
    return int(round(n, -digits))


Z = 1.645          # a range that holds the true number about 90 times in 100
ROUGH_ABOVE = 0.5  # when the range reaches further than half the estimate either way, give only its size


def rough(n: float) -> str:
    """The size of a number known only roughly."""
    for limit, words in ((100, "a few dozen"), (1000, "a few hundred"), (10000, "a few thousand")):
        if n < limit:
            return words
    return "tens of thousands"


def amount(n: float, estimated: bool, spread: float | None = None) -> str:
    """'3'; for an estimate 'about 16,000', with spread 'about 1,100, likely 900 to 1,300', or 'a few dozen' when
    too few sampled comments stand behind it. Without spread (texts shown to a model) an estimate is 'about N'."""
    if not estimated:
        return f"{int(round(n)):,}"
    if spread is None:
        return f"about {rounded(n):,}"
    if Z * spread > ROUGH_ABOVE * n:
        return rough(n)
    low, high = rounded(max(n - Z * spread, 1)), rounded(n + Z * spread)
    if low == high:
        return f"about {rounded(n):,}"
    return f"about {rounded(n):,}, likely {low:,} to {high:,}"


def count(n: float, estimated: bool, noun: str = "comment", spread: float | None = None) -> str:
    """'3 comments', '1 comment', 'about 16,000 comments', 'about 1,100 comments, likely 900 to 1,300' or
    'a few dozen comments'."""
    if not estimated:
        n = int(round(n))
        return f"{n:,} {noun}{'' if n == 1 else 's'}"
    words = amount(n, estimated, spread)
    head, _, tail = words.partition(", likely")
    return f"{head} {noun}s" + (f", likely{tail}" if tail else "")
