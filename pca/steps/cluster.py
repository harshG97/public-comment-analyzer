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

1. list topics, 2. assign every claim to a topic (dockets over 1,100 claims only),
3. list the points in each pile, 4. assign every claim to a point,
5. group the points in each pile into arguments,
6. group those arguments across piles (dockets over 1,100 claims only).

Most dockets run only rounds 3 to 5, listing points from up to 1,100 claims in one call. The topic rounds were
first used from 300 claims on an untested assumption; listing from the whole docket did as well or better on
the two 140-comment dockets, and much better on the one-sided one (entry 33).

Round 6 exists because topics cut across positions. On a docket where nearly
every commenter opposed the rule, each topic pile produced its own "oppose the
rule" argument, one per kind of reason, and the same position appeared five
times with its supporters split between them. So topics are only a way to keep
each listing call small. The final arguments span topics, and each point
remembers the topic it came from.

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

SPLIT_ABOVE = 1100     # a docket with more claims than this is split into topics first (entry 33, tested at 1,100)
INDUCE_SAMPLE = 1100   # most claims shown when listing topics or points; a larger pile is sampled
LIST_SMALL = 300       # listing calls that show up to this many claims keep the output limit they always had
LIST_MAX_TOKENS = 21000  # for larger listings: about twice the longest seen, and under the limit for live calls
TOPIC_SIZE = 1000      # claims per topic to aim for when a docket is split. Was 150: smaller piles scattered claims
                       # that make the same point and made many more points and arguments (entries 33 to 35)
ASSIGN_CHUNK = 40      # claims per assignment call
MIN_TOPIC = 5          # a topic with fewer claims is folded into "Other"
MAX_TOPICS = 25        # most topics asked for. A very large docket may raise it, so piles stay near TOPIC_SIZE
JOIN_MAX = 100         # most arguments in one call of round 6; more are joined in steps. 150 once ran out of output room
JOIN_MIN_SHRINK = 0.05  # joining in steps goes on only while a step joins at least this share of the arguments
JOIN_MAX_STEPS = 4      # and for at most this many steps (the ICE docket took about 25, joining a few each time)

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


LIST_SPLITS = 2        # a pile whose points cannot be listed is listed in halves, and a half that fails in quarters
LIST_SPLIT_MIN = 40    # piles smaller than this are not split further


def halves(claims: list[Claim]) -> list[list[Claim]]:
    """A pile cut in two for listing its points separately: every other claim, so each half spans the whole pile.
    Used when one listing call cannot hold all the points, as when one ICE topic was cut off at 21,000 tokens four
    times. A point found in both halves appears twice; round 5 puts the two in one argument."""
    claims = ordered(claims)
    return [claims[0::2], claims[1::2]]


def sample(claims: list[Claim], size: int = INDUCE_SAMPLE) -> list[Claim]:
    """At most size claims, evenly spaced through the pile so every part of the docket is seen."""
    claims = ordered(claims)
    if len(claims) <= size:
        return claims
    step = len(claims) / size
    return [claims[int(i * step)] for i in range(size)]


def topics_wanted(claim_count: int, max_topics: int = MAX_TOPICS, topic_size: int = TOPIC_SIZE) -> int:
    """How many topics to ask for: about one per topic_size claims, between 3 and max_topics."""
    return max(3, min(max_topics, round(claim_count / topic_size)))


def _numbered(texts: list[str]) -> str:
    return "\n".join(f"[{number}] {' '.join(text.split())}" for number, text in enumerate(texts, start=1))


def _header(rule: str) -> str:
    return f"RULE: {rule}\n\n" if rule else ""


# ---- listing: topics, or the points in a pile ----
def induce_request(claims: list[Claim], kind: str, rule: str = "", model: str = SONNET,
                   model_defaults: bool = True, max_topics: int = MAX_TOPICS, sample_size: int = INDUCE_SAMPLE,
                   topic_size: int = TOPIC_SIZE) -> Request:
    """Ask for the list of topics (kind="topics") or points (kind="points") in a pile of claims.

    Runs at the model's default effort unless model_defaults is False: listing what a few hundred claims say is
    the kind of task where low effort made the single-call baseline shallow. Low effort is an option for very
    large dockets, where these calls are made for hundreds of piles.
    """
    shown = sample(claims, sample_size)
    ask = f"Return about {topics_wanted(len(claims), max_topics, topic_size)} topics.\n\n" if kind == "topics" else ""
    return Request(
        model=model,
        system=load_prompt(f"cluster_{kind}"),
        user=f"{_header(rule)}{ask}CLAIMS\n{_numbered([c.text for c in shown])}",
        schema=SCHEMAS[kind],
        purpose=f"cluster_{kind}",
        # both kept under the size at which the SDK insists on streaming, so live mode works. A listing from
        # more than LIST_SMALL claims gets room for a longer list; the longest seen used about 9,600 tokens
        max_tokens=16000 if len(shown) <= LIST_SMALL else LIST_MAX_TOKENS,
        model_defaults=model_defaults,
        expected_output_tokens=1500 if kind == "topics" else 40 * max(len(shown) // 2, 10),
    )


# ---- piles by embedding, instead of rounds 1 and 2 ----
NAME_SAMPLE = 40       # claims shown when naming a pile formed by embedding
_NAME_SCHEMA = {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"],
                "additionalProperties": False}


def embedding_piles(claims: list[Claim], piles: int, seed: str, embedder=None) -> list[list[Claim]]:
    """Cut a large docket into piles by k-means on the claims' embeddings, largest pile first.

    An alternative to listing topics and assigning every claim to one. Piles are by subject, so the same position
    can still land in several of them, and round 6 is still needed.
    """
    from pca.embed import Embedder, kmeans

    ordered_claims = ordered(claims)
    labels = kmeans((embedder or Embedder()).embed([c.text for c in ordered_claims]), piles, seed)
    grouped: dict[int, list[Claim]] = {}
    for claim, label in zip(ordered_claims, labels):
        grouped.setdefault(label, []).append(claim)
    return sorted(grouped.values(), key=lambda pile: (-len(pile), pile[0].claim_id))


def name_request(claims: list[Claim], rule: str = "", model: str = HAIKU) -> Request:
    """Ask for a short title for a pile formed by embedding, from a sample of its claims."""
    shown = sample(claims, NAME_SAMPLE)
    return Request(model=model, system=load_prompt("cluster_name"), user=f"{_header(rule)}CLAIMS\n{_numbered([c.text for c in shown])}",
                   schema=_NAME_SCHEMA, purpose="cluster_name", max_tokens=1000, expected_output_tokens=30)


def parse_name(result: Result | None, fallback: str) -> str:
    title = " ".join(((result.data or {}).get("title") or "").split()) if result is not None and result.ok else ""
    return title or fallback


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
def build_points(claims: list[Claim], groups: list[Group], assignment: dict[str, int],
                 topic: str = "") -> tuple[list[Point], list[Claim]]:
    """The points that at least one claim makes, most widely made first, and the claims that fitted none."""
    members: dict[int, list[Claim]] = {}
    for claim in ordered(claims):
        members.setdefault(assignment.get(claim.claim_id, 0), []).append(claim)
    points = [
        Point(title=group.title, text=group.text, topic=topic, claim_ids=[c.claim_id for c in members[number]],
              comment_ids=list(dict.fromkeys(c.comment_id for c in members[number])))
        for number, group in enumerate(groups, start=1) if members.get(number)
    ]
    points.sort(key=lambda p: -len(p.comment_ids))  # stable, so ties keep the listed order
    return points, members.get(0, [])


def merge_request(points: list[Point], rule: str = "", model: str = SONNET, model_defaults: bool = True) -> Request | None:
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
        model_defaults=model_defaults,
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


# ---- grouping arguments across piles ----
def across_request(arguments: list[Argument], rule: str = "", model: str = SONNET, model_defaults: bool = True) -> Request | None:
    """Ask which arguments from different piles take the same position. Uses the same prompt as grouping points."""
    return merge_request([Point(title=a.title, text=a.text, claim_ids=a.claim_ids, comment_ids=a.comment_ids) for a in arguments],
                         rule, model, model_defaults)


def join_chunks(arguments: list[Argument], join_max: int = JOIN_MAX, step: int = 1) -> list[list[Argument]]:
    """Round 6 in steps, for a docket with more arguments than one call can group well.

    The numbered arguments are cut into chunks of at most join_max, and each chunk is joined on its own. The first
    step cuts them in pile order. Later steps deal them out in turn, so that arguments that sat in different chunks
    before now meet; cut in the same order again, a chunk would mostly hold what it held before. One chunk means the
    usual single call.
    """
    numbered = [a for a in arguments if not a.unclustered]
    if len(numbered) <= join_max:
        return [numbered]
    count = -(-len(numbered) // join_max)
    if step == 1:
        return [numbered[i:i + join_max] for i in range(0, len(numbered), join_max)]
    return [numbered[i::count] for i in range(count)]


def combine_across(docket_id: str, arguments: list[Argument], merged: list[Merged],
                   commenter_groups: dict[str, str] | None = None) -> list[Argument]:
    """Final arguments for a docket that was split into topics.

    arguments: the per-pile arguments, in the order they were numbered for across_request, followed by any
    unclustered ones. merged: the grouping of the numbered ones. Arguments in one group become a single
    argument holding all their points, most widely made first.
    """
    commenter_groups = commenter_groups or {}
    numbered = [a for a in arguments if not a.unclustered]
    combined = []
    for group in merged:
        members = [numbered[n - 1] for n in group.members]
        points = sorted((p for a in members for p in a.points), key=lambda p: -len(p.comment_ids))
        comments = list(dict.fromkeys(c for a in members for c in a.comment_ids))
        stances = Counter()
        for a in members:
            stances.update(a.stance_counts)
        largest = max(members, key=lambda a: len(a.comment_ids))
        topics = {a.topic for a in members}
        title, text = (group.title, group.text) if group.title and len(members) > 1 else (largest.title, largest.text)
        combined.append(Argument(
            argument_id="", docket_id=docket_id, provision_id=largest.provision_id, title=title, text=text,
            topic=topics.pop() if len(topics) == 1 else "",
            stance=stances.most_common(1)[0][0] if stances else largest.stance,
            points=points, claim_ids=[c for a in members for c in a.claim_ids], comment_ids=comments,
            counts_by_group=dict(Counter(commenter_groups.get(c, "other") for c in comments)),
            stance_counts=dict(stances),
        ))
    combined.sort(key=lambda a: -len(a.comment_ids))
    final = combined + [a for a in arguments if a.unclustered]
    return [a.model_copy(update={"argument_id": f"{docket_id}::arg::{n}"}) for n, a in enumerate(final, start=1)]
