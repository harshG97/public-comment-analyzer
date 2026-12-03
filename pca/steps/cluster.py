"""Cluster claims into arguments: the distinct positions commenters take.

The readers write one claim per point per comment, so a position held by fifty
commenters arrives as fifty or more claims in as many wordings. This step
turns them into one argument, with the specific points made for it underneath.

Three levels, for a large docket:

    topic      a part of the rule or an issue (only for dockets with many claims)
    argument   one position or request: "the deadline should be longer"
    point      one specific thing said for it: "parts take months to arrive"
    claims     the readers' output, each tied to its sentences

A model is never asked to sort a long list in one go. Each round is either
"list what is here" or "which one does this belong to":

1. list topics, 2. assign every claim to a topic (large dockets only),
3. list the points in each pile, 4. assign every claim to a point,
5. group the points into arguments.

Two simpler designs were tried on the dev set first. Listing fine-grained
arguments directly kept claims apart well but split one position across many
arguments (half the claim pairs matched to the same agency point ended up
separated). Asking for coarse arguments directly left a fifth of the claims
fitting none of them. Listing points first keeps every claim placed, and
grouping the points afterwards gives the coarser level without losing them.

Code does the bookkeeping: every claim ends in exactly one point and every
point in exactly one argument. A claim that fits no point becomes an argument
of its own, marked unclustered. An argument's stance is the majority stance of
its claims, which the readers judged with the whole comment in view.

Provisions are not used to split the claims. On the evaluation dockets most
claims are not tied to a provision, so they would nearly all land in one pile.

All functions here are pure: they build requests and read results. The caller
runs the rounds (scripts/run_cluster.py, later the graph).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from pca.llm import HAIKU, SONNET, Request, Result
from pca.prompts import load_prompt
from pca.schemas import Argument, Claim, Point

SPLIT_ABOVE = 300      # a docket with more claims than this is split into topics first
INDUCE_SAMPLE = 300    # most claims shown when listing topics or points; a larger pile is sampled
TOPIC_SIZE = 150       # claims per topic to aim for. Smaller topics scatter claims that make the same point
ASSIGN_CHUNK = 40      # claims per assignment call
MIN_TOPIC = 5          # a topic with fewer claims is folded into "Other"

_GROUP = {"type": "object",
          "properties": {"title": {"type": "string"}, "description": {"type": "string"}},
          "required": ["title", "description"], "additionalProperties": False}
_POINT = {"type": "object",
          "properties": {"title": {"type": "string"}, "statement": {"type": "string"}},
          "required": ["title", "statement"], "additionalProperties": False}
SCHEMAS = {
    "topics": {"type": "object", "properties": {"topics": {"type": "array", "items": _GROUP}},
               "required": ["topics"], "additionalProperties": False},
    "points": {"type": "object", "properties": {"points": {"type": "array", "items": _POINT}},
               "required": ["points"], "additionalProperties": False},
}
ASSIGN_SCHEMA = {
    "type": "object",
    "properties": {"assignments": {"type": "array", "items": {
        "type": "object",
        "properties": {"claim": {"type": "integer"}, "group": {"type": "integer"}},
        "required": ["claim", "group"], "additionalProperties": False}}},
    "required": ["assignments"], "additionalProperties": False,
}
MERGE_SCHEMA = {
    "type": "object",
    "properties": {"arguments": {"type": "array", "items": {
        "type": "object",
        "properties": {"title": {"type": "string"}, "statement": {"type": "string"},
                       "points": {"type": "array", "items": {"type": "integer"}}},
        "required": ["title", "statement", "points"], "additionalProperties": False}}},
    "required": ["arguments"], "additionalProperties": False,
}


@dataclass
class Group:
    """A topic or a point, as listed by the model."""

    title: str
    text: str


@dataclass
class Merged:
    """An argument, as grouped by the model: a title, a statement and the points in it (positions in the list it was shown)."""

    title: str
    text: str
    members: list[int] = field(default_factory=list)


def ordered(claims: list[Claim]) -> list[Claim]:
    return sorted(claims, key=lambda c: c.claim_id)


def sample(claims: list[Claim], size: int = INDUCE_SAMPLE) -> list[Claim]:
    """At most size claims, evenly spaced through the pile so every part of the docket is seen."""
    claims = ordered(claims)
    if len(claims) <= size:
        return claims
    step = len(claims) / size
    return [claims[int(i * step)] for i in range(size)]


def topics_wanted(claim_count: int) -> int:
    """How many topics to ask for: about one per TOPIC_SIZE claims, between 3 and 25."""
    return max(3, min(25, round(claim_count / TOPIC_SIZE)))


def _numbered(texts: list[str]) -> str:
    return "\n".join(f"[{number}] {' '.join(text.split())}" for number, text in enumerate(texts, start=1))


def _header(rule: str) -> str:
    return f"RULE: {rule}\n\n" if rule else ""


# ---- listing: topics, or the points in a pile ----
def induce_request(claims: list[Claim], kind: str, rule: str = "", model: str = SONNET) -> Request:
    """Ask for the list of topics (kind="topics") or points (kind="points") in a pile of claims.

    Runs at the model's default effort: listing what a few hundred claims say is
    the kind of task where low effort made the single-call baseline shallow.
    """
    shown = sample(claims)
    ask = f"Return about {topics_wanted(len(claims))} topics.\n\n" if kind == "topics" else ""
    return Request(
        model=model,
        system=load_prompt(f"cluster_{kind}"),
        user=f"{_header(rule)}{ask}CLAIMS\n{_numbered([c.text for c in shown])}",
        schema=SCHEMAS[kind],
        purpose=f"cluster_{kind}",
        max_tokens=16000,  # kept under the size at which the SDK insists on streaming, so live mode works
        model_defaults=True,
        expected_output_tokens=1500 if kind == "topics" else 40 * max(len(shown) // 2, 10),
    )


def parse_groups(result: Result | None, kind: str) -> list[Group]:
    """The topics or points a model listed. Empty if the call failed."""
    if result is None or not result.ok:
        return []
    groups = []
    for item in result.data.get(kind, []):
        title = " ".join((item.get("title") or "").split())
        text = " ".join((item.get("description" if kind == "topics" else "statement") or "").split())
        if title and text:
            groups.append(Group(title=title, text=text))
    return groups


# ---- assigning claims to topics or points ----
def assign_requests(claims: list[Claim], groups: list[Group], kind: str, rule: str = "",
                    model: str = HAIKU) -> list[tuple[Request, list[Claim]]]:
    """One (request, claims) pair per chunk of claims. The list of groups is shared by all chunks, so it is cached."""
    if not groups:
        return []
    claims = ordered(claims)
    listing = _numbered([f"{group.title}: {group.text}" for group in groups])
    context = f"{_header(rule)}{kind.upper()}\n{listing}"
    prepared = []
    for start in range(0, len(claims), ASSIGN_CHUNK):
        chunk = claims[start:start + ASSIGN_CHUNK]
        prepared.append((Request(
            model=model,
            system=load_prompt(f"cluster_assign_{kind}"),
            context=context,
            user=f"CLAIMS\n{_numbered([c.text for c in chunk])}",
            schema=ASSIGN_SCHEMA,
            purpose=f"cluster_assign_{kind}",
            max_tokens=4000,
            expected_output_tokens=15 * len(chunk),
        ), chunk))
    return prepared


def collect_assignments(prepared: list[tuple[Request, list[Claim]]], results: dict[str, Result],
                        group_count: int) -> dict[str, int]:
    """claim_id -> group number (1-based), or 0 when the model placed it nowhere, gave a bad number, or the call failed."""
    assignment: dict[str, int] = {}
    for request, chunk in prepared:
        result = results.get(request.key)
        answered: dict[int, int] = {}
        if result is not None and result.ok:
            for item in result.data.get("assignments", []):
                number, group = item.get("claim"), item.get("group")
                if isinstance(number, int) and isinstance(group, int) and 1 <= number <= len(chunk):
                    answered.setdefault(number, group if 1 <= group <= group_count else 0)
        for number, claim in enumerate(chunk, start=1):
            assignment[claim.claim_id] = answered.get(number, 0)
    return assignment


def split_by_topic(claims: list[Claim], topics: list[Group], assignment: dict[str, int]) -> dict[str, list[Claim]]:
    """topic title -> claims. Small topics and unplaced claims go to "Other"."""
    piles: dict[int, list[Claim]] = {}
    for claim in ordered(claims):
        piles.setdefault(assignment.get(claim.claim_id, 0), []).append(claim)
    buckets: dict[str, list[Claim]] = {}
    other: list[Claim] = []
    for number, pile in sorted(piles.items()):
        if number == 0 or len(pile) < MIN_TOPIC:
            other.extend(pile)
        else:
            buckets[topics[number - 1].title] = pile
    if other:
        buckets["Other"] = other
    return buckets


# ---- points with their claims, and grouping them into arguments ----
def build_points(claims: list[Claim], groups: list[Group], assignment: dict[str, int]) -> tuple[list[Point], list[Claim]]:
    """The points that at least one claim makes, most widely made first, and the claims that fitted none."""
    members: dict[int, list[Claim]] = {}
    for claim in ordered(claims):
        members.setdefault(assignment.get(claim.claim_id, 0), []).append(claim)
    points = [
        Point(title=group.title, text=group.text, claim_ids=[c.claim_id for c in members[number]],
              comment_ids=list(dict.fromkeys(c.comment_id for c in members[number])))
        for number, group in enumerate(groups, start=1) if members.get(number)
    ]
    points.sort(key=lambda p: -len(p.comment_ids))  # stable, so ties keep the listed order
    return points, members.get(0, [])


def merge_request(points: list[Point], rule: str = "", model: str = SONNET) -> Request | None:
    """Ask which points belong to the same argument. No request when there is nothing to group."""
    if len(points) < 2:
        return None
    listing = _numbered([f"{p.title}: {p.text} ({len(p.comment_ids)} comment{'s' if len(p.comment_ids) != 1 else ''})"
                         for p in points])
    return Request(
        model=model,
        system=load_prompt("cluster_merge"),
        user=f"{_header(rule)}POINTS\n{listing}",
        schema=MERGE_SCHEMA,
        purpose="cluster_merge",
        max_tokens=16000,
        model_defaults=True,
        expected_output_tokens=60 * max(len(points) // 2, 5),
    )


def parse_merge(result: Result | None, point_count: int) -> list[Merged]:
    """The model's grouping, repaired so that every point is in exactly one argument.

    A point named twice stays where it was named first. A point the model left
    out, and every point when the call failed, becomes an argument by itself.
    """
    merged, seen = [], set()
    if result is not None and result.ok:
        for item in result.data.get("arguments", []):
            members = [n for n in dict.fromkeys(item.get("points") or [])
                       if isinstance(n, int) and 1 <= n <= point_count and n not in seen]
            title = " ".join((item.get("title") or "").split())
            text = " ".join((item.get("statement") or "").split())
            if members and title and text:
                seen.update(members)
                merged.append(Merged(title=title, text=text, members=members))
    merged += [Merged(title="", text="", members=[n]) for n in range(1, point_count + 1) if n not in seen]
    return merged


def build_arguments(docket_id: str, topic: str, slot: int, claims: list[Claim], points: list[Point],
                    unplaced: list[Claim], merged: list[Merged],
                    commenter_groups: dict[str, str] | None = None) -> list[Argument]:
    """Arguments for one pile of claims. Every claim lands in exactly one; unplaced claims each become their own."""
    commenter_groups = commenter_groups or {}
    by_id = {c.claim_id: c for c in claims}

    def make(index: int, title: str, text: str, parts: list[Point], group: list[Claim], unclustered: bool = False) -> Argument:
        comments = list(dict.fromkeys(c.comment_id for c in group))
        provisions = Counter(c.provision_ids[0] for c in group if c.provision_ids).most_common(1)
        stances = Counter(c.stance for c in group)
        return Argument(
            argument_id=f"{docket_id}::arg::{slot}.{index}",
            docket_id=docket_id,
            provision_id=provisions[0][0] if provisions and provisions[0][1] * 2 >= len(group) else "general",
            title=title, text=text, topic=topic,
            stance=stances.most_common(1)[0][0],
            points=parts,
            claim_ids=[c.claim_id for c in group],
            comment_ids=comments,
            counts_by_group=dict(Counter(commenter_groups.get(comment_id, "other") for comment_id in comments)),
            stance_counts=dict(stances),
            unclustered=unclustered,
        )

    arguments = []
    for group in merged:
        parts = [points[n - 1] for n in group.members]
        members = [by_id[claim_id] for part in parts for claim_id in part.claim_ids]
        # an argument the model did not name (one point alone, or a failed call) takes its point's wording
        title, text = (group.title, group.text) if group.title else (parts[0].title, parts[0].text)
        arguments.append((title, text, parts, members))
    arguments.sort(key=lambda a: -len({c.comment_id for c in a[3]}))
    built = [make(index, title, text, parts, members) for index, (title, text, parts, members) in enumerate(arguments, start=1)]
    for claim in unplaced:
        built.append(make(len(built) + 1, "", claim.text, [], [claim], unclustered=True))
    return built
