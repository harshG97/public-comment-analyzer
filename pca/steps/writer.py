"""Writer: turn a docket's arguments into a readable summary whose every statement can be traced.

The model writes statements and says which arguments or points each rests on.
It never writes a count: software adds the number of comments behind each
statement from what it cites, and builds the facts block and the appendix.
A statement about one point cites that point, so its count is the point's and
not the whole argument's. The only quantity the writer is told is whether an
argument or point came from a single commenter, with a tag saying which, so it
can write "a commenter" and fold one commenter's related points into a single
statement instead of a line each.

Two kinds of call. "sections" covers one pile of arguments (a topic, or a
whole small docket) and returns headed sections of statements. "overview"
sees the most widely made arguments in the docket and returns a few opening
statements. Both use the same prompt and the same statement format.

A third, small call judges the overall sentiment of the comments: in favour,
neutral or against. The label is the model's. The counted stances stay in the
facts table.

Everything here is pure: build requests, read results, render. The checks on
what the model wrote are in report_check.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from pca.llm import SONNET, Request, Result
from pca.prompts import load_prompt
from pca.schemas import Argument
from pca.steps.sampling import Weights, amount, count, rounded

SECTION_ARGUMENTS = 60   # most arguments shown in one sections call; the rest appear only in the appendix
OVERVIEW_ARGUMENTS = 15  # the overview sees this many of the most widely made arguments
POINTS_SHOWN = 12        # points listed under an argument in the prompt, unless the caller chooses the points itself
_SOURCE = re.compile(r"^\s*(\d+)(?:\.(\d+))?\s*$")

_STATEMENT = {
    "type": "object",
    "properties": {"text": {"type": "string"}, "sources": {"type": "array", "items": {"type": "string"}}},
    "required": ["text", "sources"], "additionalProperties": False,
}
SCHEMAS = {
    "overview": {"type": "object", "properties": {"statements": {"type": "array", "items": _STATEMENT}},
                 "required": ["statements"], "additionalProperties": False},
    "sections": {"type": "object", "properties": {"sections": {"type": "array", "items": {
        "type": "object",
        "properties": {"heading": {"type": "string"}, "statements": {"type": "array", "items": _STATEMENT}},
        "required": ["heading", "statements"], "additionalProperties": False}}},
        "required": ["sections"], "additionalProperties": False},
}
_OVERVIEW = ("Return an overview: three to six statements that tell a reader what the comments as a whole said, "
             "starting with the most widely made positions and including the main disagreement if there is one.")
_SECTIONS = "Return the sections of the summary. Group related arguments under a short heading, and under each heading write the statements. "
# Two styles of summary. Both get the same checks, counts and arguments file.
#   selective  written for the public. Code chooses the arguments and points to cover (widely made ones, and for a
#              finished rule those the agency answered) and the writer covers each. The arguments file is the
#              complete record, and for a finished rule steps/agency.py lists every argument the agency answered.
#   complete   written for agency staff. The writer must cover every argument, with rules for how many statements each
#              gets, and is shown which single-commenter points share a comment. About half as long again on the dev set.
# For a finished rule the caller has already chosen the arguments (steps/agency.py), so the selective writer covers all it is shown.
_CHOSEN = (_SECTIONS + "Every argument in this list was chosen for the summary. Cover each one. "
           "Only some of an argument's points are listed, so their numbers can skip; cite a point by the number shown.")
STYLES = {
    "selective": {"prompt": "writer", "tags": False,
                  "overview": _OVERVIEW, "sections": _SECTIONS + "Cover every argument that more than one commenter made."},
    "complete": {"prompt": "writer_complete", "tags": True,
                 "overview": _OVERVIEW,
                 "sections": _SECTIONS + "Cover every argument, with the number of statements per argument that the rules give."},
}


@dataclass
class Statement:
    text: str
    # What the statement cites: (argument_id, None) for a whole argument, (argument_id, k) for its k-th point, counting from 0.
    sources: list[tuple[str, int | None]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)   # filled by report_check; a statement with problems is not shown

    @property
    def argument_ids(self) -> list[str]:
        return list(dict.fromkeys(argument_id for argument_id, _ in self.sources))


@dataclass
class Section:
    heading: str
    statements: list[Statement] = field(default_factory=list)


def size(item) -> float:
    """How many comments an argument or point stands for: its weight in a sampled docket, otherwise its comments."""
    return item.weight if getattr(item, "weight", None) is not None else len(item.comment_ids)


def short_count(item) -> str:
    """'3', or for a number from a sample 'about 240, likely 180 to 300' or 'a few hundred' (sampling.amount)."""
    return amount(size(item), getattr(item, "estimated", False), getattr(item, "spread", None))


def ranked(arguments: list[Argument]) -> list[Argument]:
    """Arguments that grouped at least one point, most widely made first."""
    return sorted((a for a in arguments if not a.unclustered), key=lambda a: (-size(a), a.argument_id))


def commenter_tags(arguments: list[Argument]) -> dict[str, str]:
    """comment_id -> a short tag (c1, c2, ...) for every comment that is the only source of some argument or point."""
    tags: dict[str, str] = {}
    for argument in arguments:
        for comments in [argument.comment_ids, *(p.comment_ids for p in argument.points[:POINTS_SHOWN])]:
            if len(comments) == 1:
                tags.setdefault(comments[0], f"c{len(tags) + 1}")
    return tags


def describe(argument: Argument, number: int | None = None, only: set[int] | None = None,
             tags: dict[str, str] | None = None) -> str:
    """One argument as the writer and the report check see it.

    No counts: kinds of commenter are named, not numbered. The one exception is the mark "one commenter",
    with a tag when tags are given, so the writer can tell which single-commenter points share a comment.
    number: the argument's number in a listing, so its points can be numbered 3.1, 3.2. only: show just these points,
    under their own numbers; without it the first POINTS_SHOWN are shown.
    """
    def one(item) -> str:
        comments = item.comment_ids
        if len(comments) != 1 or size(item) != 1:  # a form letter or a sampled comment stands for more than one
            return ""
        return f"one commenter, {tags[comments[0]]}" if tags and comments[0] in tags else "one commenter"

    kinds = ", ".join(sorted(argument.counts_by_group, key=lambda k: -argument.counts_by_group[k])) or "not recorded"
    single = one(argument)
    lines = [f"{argument.title}: {argument.text}", f"   stance: {argument.stance}; made by: {kinds}" + (f"; {single}" if single else "")]
    for k, point in enumerate(argument.points):
        if (k < POINTS_SHOWN) if only is None else (k in only):
            label = f"[{number}.{k + 1}]" if number is not None else "-"
            mark = f" ({one(point)})" if one(point) and not single else ""
            lines.append(f"   {label} {point.title}: {point.text}{mark}")
    return "\n".join(lines)


def listing(arguments: list[Argument], with_tags: bool = False, points: dict[str, set[int]] | None = None) -> str:
    """points: argument_id -> the points to list under it, all of them. Without it the first POINTS_SHOWN of each are listed."""
    tags = commenter_tags(arguments) if with_tags else None
    return "\n".join(f"[{number}] " + describe(argument, number, None if points is None else points.get(argument.argument_id, set()), tags)
                     for number, argument in enumerate(arguments, start=1))


SENTIMENTS = ["in favour", "neutral", "against"]
_SENTIMENT = {"type": "object",
              "properties": {"sentiment": {"type": "string", "enum": SENTIMENTS}, "reason": {"type": "string"}},
              "required": ["sentiment", "reason"], "additionalProperties": False}


def sentiment_request(arguments: list[Argument], stance_counts: str, rule: str = "", model: str = SONNET) -> Request | None:
    """A call that labels the overall sentiment. Unlike the writer, it is shown counts: it writes no statement."""
    shown = ranked(arguments)[:OVERVIEW_ARGUMENTS]
    if not shown:
        return None
    lines = [f"[{n}] ({a.stance}; {count(size(a), a.estimated)}) {a.title}: {a.text}" for n, a in enumerate(shown, start=1)]
    return Request(
        model=model,
        system=load_prompt("sentiment"),
        user=((f"RULE: {rule}\n" if rule else "") + f"COMMENTS BY MAIN STANCE: {stance_counts}\n\n"
              "ARGUMENTS, most widely made first\n" + "\n".join(lines)),
        schema=_SENTIMENT,
        purpose="writer_sentiment",
        max_tokens=16000,
        model_defaults=True,
        expected_output_tokens=150,
    )


def parse_sentiment(result: Result | None) -> tuple[str, str] | None:
    """(label, reason), or None when the call failed or returned something else."""
    if result is None or not result.ok or result.data.get("sentiment") not in SENTIMENTS:
        return None
    return result.data["sentiment"], " ".join((result.data.get("reason") or "").split())


def build_request(arguments: list[Argument], kind: str, rule: str = "", topic: str = "",
                  model: str = SONNET, style: str = "selective", chosen: bool = False,
                  points: dict[str, set[int]] | None = None) -> tuple[Request, list[Argument]] | None:
    """A writer call and the arguments it shows, in the order they are numbered. None when there is nothing to write about.

    chosen: the caller has already picked the arguments to cover, so a sections call is told to cover every one.
    points: argument_id -> the points to list under it, when the caller has picked those too. Give parse the same.
    """
    settings = STYLES[style]
    instruction = _CHOSEN if chosen and kind == "sections" and style == "selective" else settings[kind]
    shown = ranked(arguments)[:OVERVIEW_ARGUMENTS if kind == "overview" else SECTION_ARGUMENTS]
    if not shown:
        return None
    header = (f"RULE: {rule}\n" if rule else "") + (f"TOPIC: {topic}\n" if topic else "")
    request = Request(
        model=model,
        system=load_prompt(settings["prompt"]),
        user=f"{header}\n{instruction}\n\nARGUMENTS\n{listing(shown, settings['tags'], points)}".strip(),
        schema=SCHEMAS[kind],
        purpose=f"writer_{kind}",
        max_tokens=16000,
        model_defaults=True,
        expected_output_tokens=600 if kind == "overview" else 60 * len(shown) + 400,
    )
    return request, shown


def _statements(items, shown: list[Argument], points: dict[str, set[int]] | None = None) -> list[Statement]:
    statements = []
    for item in items or []:
        text = " ".join((item.get("text") or "").split())
        sources: list[tuple[str, int | None]] = []
        for raw in item.get("sources") or []:
            match = _SOURCE.match(str(raw))
            if not match:
                continue
            n, k = int(match.group(1)), match.group(2)
            if not 1 <= n <= len(shown):
                continue
            argument = shown[n - 1]
            if k is None:
                source = (argument.argument_id, None)
            elif (1 <= int(k) <= min(len(argument.points), POINTS_SHOWN) if points is None
                  else int(k) - 1 in points.get(argument.argument_id, set())):
                source = (argument.argument_id, int(k) - 1)
            else:
                continue  # a point that was not shown
            if source not in sources:
                sources.append(source)
        if text:
            # sources that point at nothing are left out here; a statement left with none is caught by the report check
            statements.append(Statement(text=text, sources=sources))
    return statements


def parse(result: Result | None, kind: str, shown: list[Argument], points: dict[str, set[int]] | None = None) -> list[Section]:
    """What the writer returned, as sections. An overview comes back as one section with no heading. Empty if the call failed.

    points: the points that were listed, as given to build_request. A cited point that was not listed is dropped.
    """
    if result is None or not result.ok:
        return []
    if kind == "overview":
        statements = _statements(result.data.get("statements"), shown, points)
        return [Section(heading="", statements=statements)] if statements else []
    sections = []
    for item in result.data.get("sections") or []:
        statements = _statements(item.get("statements"), shown, points)
        if statements:
            sections.append(Section(heading=" ".join((item.get("heading") or "").split()), statements=statements))
    return sections


_SINGLE = re.compile(r"^(?:A|One) commenter('s)?\b")


def agree(text: str, comments: float) -> str:
    """Make a statement's opening agree with its count. The writer is told only which points come from one commenter,
    so for the rest it guesses from the claims' wording, and sometimes writes "A commenter said" over 14 comments."""
    if comments < 1.5:
        return text
    return _SINGLE.sub(lambda m: "Commenters'" if m.group(1) else "Commenters", text, count=1)


def comments_behind(statement: Statement, by_id: dict[str, Argument]) -> int:
    """Distinct comments behind a statement: the union over the points and whole arguments it cites."""
    return len(comment_ids_behind(statement, by_id))


def comment_ids_behind(statement: Statement, by_id: dict[str, Argument]) -> set[str]:
    comments: set[str] = set()
    for argument_id, k in statement.sources:
        argument = by_id.get(argument_id)
        if argument is None:
            continue
        comments.update(argument.comment_ids if k is None else argument.points[k].comment_ids)
    return comments


def cited_points(statement: Statement) -> dict[str, set[int] | None]:
    """argument_id -> the points cited in it, or None when the whole argument is cited."""
    cited: dict[str, set[int] | None] = {}
    for argument_id, k in statement.sources:
        if k is None:
            cited[argument_id] = None
        elif cited.get(argument_id, set()) is not None:
            cited.setdefault(argument_id, set()).add(k)
    return cited


def _labels(arguments: list[Argument]) -> dict[str, str]:
    return {a.argument_id: f"A{n}" for n, a in enumerate(ranked(arguments), start=1)}


def render(title: str, facts: list[tuple[str, str]], overview: list[Section], body: list[tuple[str, list[Section]]],
           arguments: list[Argument], appendix_name: str = "", after_body: list[str] | None = None,
           sentiment: str = "", weights: Weights | None = None, stance_counts: str = "") -> str:
    """The summary as markdown. Counts and labels are filled in here, never by the model.

    facts: (label, value) rows computed by the caller. body: (topic, sections) pairs; topic is "" for a docket that
    was not split. appendix_name: the file that lists every argument, linked from the header. after_body: ready-made
    lines placed after the sections, such as what the agency answered. sentiment: the model's label for the comments
    as a whole, shown before the overview. The counted stances are a row of the facts table. weights: what each comment
    stands for in a sampled docket; counts that rest on the sample are shown as "about".

    Statements that failed a check are left out without a trace here; they stay in the report's JSON file.
    """
    label = _labels(arguments)
    by_id = {a.argument_id: a for a in arguments}

    def line(statement: Statement) -> str:
        behind = comment_ids_behind(statement, by_id)
        n = (weights or Weights()).of(behind)
        cited = ", ".join(label[i] + (f".{k + 1}" if k is not None else "") for i, k in statement.sources if i in label)
        return f"- {agree(statement.text, n)} *({count(n, (weights or Weights()).is_estimate(behind), spread=(weights or Weights()).spread(behind))}; {cited})*"

    def kept(sections: list[Section]) -> list[Section]:
        return [Section(s.heading, [st for st in s.statements if not st.problems]) for s in sections
                if any(not st.problems for st in s.statements)]

    where = f" in [{appendix_name}]({appendix_name})" if appendix_name else " in the appendix"
    out = [f"# Summary of public comments: {title}", "",
           "Generated by software. After each statement come the number of comments behind it and its sources. The number is "
           "how many comments made at least one of the cited arguments (A1) or points (A1.2), counted from the data. "
           f"Every argument, with its points and a quote from a comment, is listed{where}.", "",
           "| | |", "|---|---|"] + [f"| {name} | {value} |" for name, value in facts] + [""]
    if sentiment:
        out += ["## Overall sentiment", "",
                f"**{sentiment.capitalize()}.** This is a model's reading of the comments as a whole."
                + (f" Comments by main stance: {stance_counts}." if stance_counts else ""), ""]
    if kept(overview):
        out += ["## At a glance", ""] + [line(st) for s in kept(overview) for st in s.statements] + [""]
    for topic, sections in body:
        sections = kept(sections)
        if not sections:
            continue
        if topic:
            out += [f"## {topic}", ""]
        for section in sections:
            out += [f"{'###' if topic else '##'} {section.heading or 'Other comments'}", ""] + [line(st) for st in section.statements] + [""]
    out += list(after_body or [])
    return "\n".join(out)


def render_appendix(title: str, arguments: list[Argument], quote_of) -> str:
    """Every argument with its points, counts and one verbatim quote. quote_of(argument) returns (quote, comment ID) or None."""
    label = _labels(arguments)
    out = [f"# Arguments in the public comments: {title}", "",
           "Every argument found, most widely made first. Under each: who made it, the specific points made for it with the "
           "number of comments behind each, and a quote taken word for word from a comment.", ""]
    for argument in ranked(arguments):
        by_size = sorted(argument.counts_by_group.items(), key=lambda item: -item[1])
        # in a sampled docket the kinds are named, most first, without numbers that would look more exact than the total
        kinds = ", ".join(kind if argument.estimated else f"{n} {kind}" for kind, n in by_size)
        out += [f"## {label[argument.argument_id]}. {argument.title}", "",
                f"*{argument.stance}; {count(size(argument), argument.estimated, spread=argument.spread)}: {kinds}*", "",
                argument.text, ""]
        out += [f"- **{label[argument.argument_id]}.{k + 1} {point.title}** ({short_count(point)}): {point.text}"
                for k, point in enumerate(argument.points)]
        quote = quote_of(argument)
        if quote:
            out += ["", f"> \"{quote[0]}\" ({quote[1]})"]
        out.append("")
    singles = [a for a in arguments if a.unclustered]
    if singles:
        out += ["## Claims that fitted no argument", ""] + [f"- {a.text}" for a in singles] + [""]
    return "\n".join(out)
