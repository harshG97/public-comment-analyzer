"""For a finished rule: link what the agency answered to the points commenters made.

No model is called here. The inputs are the agency's own account of the comments, taken from the final rule
(Reference A, scripts/build_reference.py), and the judge's matches between those agency points and the readers' claims
(matches.jsonl, scripts/run_eval.py). The agency's text never reaches the writer, so the summary of the comments
is the same whether or not a final rule exists.

Answers are linked at the level of a point (A3.2), not a whole argument: a widely made argument usually gets several
answers, some accepting one of its points and some rejecting another.

The summary shows two short lists: the points the agency accepted, and the most widely made points it did not accept.
The full record goes to a separate file.

The answers also decide which arguments the body of a finished rule's summary covers (selected), and which of their
points (selected_points): those made in several comments and those the agency answered. That is a choice of what to show. The writer is still given only the arguments.
"""
import math
from collections import Counter
from dataclasses import dataclass, field

from pca.schemas import Argument, ReferenceClaim, RuleDocument
from pca.steps.sampling import amount, count
from pca.steps.writer import _labels, ranked, size

# How the agency's reply is described. The label is a model's reading (reference extractor) and is not hand-checked.
DISPOSITION = {"accepted": "accepted", "partly_accepted": "accepted in part", "rejected": "not accepted",
               "noted": "noted without change", "unclear": "unclear"}
ACCEPTED = ("accepted", "partly_accepted")
QUOTE_CHARS = 400
MANY = 2             # "widely made" is never fewer than this many comments
MANY_SHARE = 0.05    # and at least this share of the comments read, so the bar rises with the size of the docket
ACCEPTED_SHOWN = 15  # rows shown in the summary; the rest are in the detail file
REJECTED_SHOWN = 10

ANSWERED_SHARE = 0.01  # an answered argument or point is covered only if at least this share of comments made it


def many(comments: int) -> int:
    """How many comments make an argument or point widely made in a docket with this many comments: 2 up to 40, 7 for 140."""
    return max(MANY, math.ceil(MANY_SHARE * comments))


def answered_floor(comments: int) -> int:
    """How many comments must make an answered argument or point for the summary to cover it: 1, so every answered one,
    below 200 comments; 219 for the 21,947 of ICEB-2025-0001, where the agency answered 623 points and covering all of
    them made a report of 18,000 words (EXPERIMENTS.md, entry 41). Every answer is still in the agency section."""
    return max(1, int(ANSWERED_SHARE * comments))


Source = tuple[str, int | None]  # (argument_id, k) for the k-th point of an argument, counting from 0; None for no point


@dataclass
class Answer:
    """One passage of the final rule in which the agency describes a comment and answers it."""

    document_id: str
    disposition: str
    response: str  # the agency's reply, in its own words
    # The points the agency says commenters made: (one-line restatement, commenters' points the judge matched to it).
    points: list[tuple[str, list[Source]]] = field(default_factory=list)

    @property
    def sources(self) -> list[Source]:
        return list(dict.fromkeys(source for _, sources in self.points for source in sources))


@dataclass
class Row:
    """One commenters' point and how the agency answered it."""

    source: Source
    label: str      # "A3.2 Parts take months"
    comments: float
    kinds: Counter  # disposition -> number of agency passages
    estimated: bool = False
    spread: float | None = None

    @property
    def accepted(self) -> bool:
        return any(self.kinds[kind] for kind in ACCEPTED)

    @property
    def rejected(self) -> bool:
        return not self.accepted and self.kinds["rejected"] > 0

    @property
    def answer(self) -> str:
        total = sum(self.kinds.values())
        return ", ".join(DISPOSITION.get(kind, "unclear") + ("" if total == 1 else f" ({n})") for kind, n in self.kinds.most_common())


def build(references: list[ReferenceClaim], matches, arguments: list[Argument], rules: list[RuleDocument]) -> list[Answer]:
    """One Answer per passage of the final rule, in the rule's order.

    references: the agency points that were judged. matches: judge.Match objects for them. An agency point is matched
    to a commenters' point when a claim the judge called the same sits in that point.
    """
    source_of: dict[str, Source] = {}
    for argument in arguments:
        if argument.unclustered:
            continue
        source_of.update({claim_id: (argument.argument_id, None) for claim_id in argument.claim_ids})
        for k, point in enumerate(argument.points):
            source_of.update({claim_id: (argument.argument_id, k) for claim_id in point.claim_ids})
    rank = {a.argument_id: n for n, a in enumerate(ranked(arguments))}
    match_of = {m.reference_id: m for m in matches if m.judged}
    text_of = {rule.document_id: {s.idx: s.text for s in rule.sentences} for rule in rules}
    passages: dict[tuple, Answer] = {}
    for reference in references:
        key = (reference.document_id, tuple(reference.sentence_ids))
        if key not in passages:
            sentences = text_of.get(reference.document_id, {})
            response = " ".join(sentences[i] for i in reference.response_sentence_ids if i in sentences)
            passages[key] = Answer(reference.document_id or "", reference.disposition or "unclear", " ".join(response.split()))
        match = match_of.get(reference.claim_id)
        found = {source_of[c] for c in (match.same if match else []) if c in source_of}
        ordered = sorted(found, key=lambda source: (rank[source[0]], -1 if source[1] is None else source[1]))
        passages[key].points.append((reference.summary or reference.text, ordered))
    return list(passages.values())


def _by_source(answers: list[Answer]) -> dict[Source, list[Answer]]:
    grouped: dict[Source, list[Answer]] = {}
    for answer in answers:
        for source in answer.sources:
            grouped.setdefault(source, []).append(answer)
    return grouped


def _source_label(source: Source, by_id: dict[str, Argument], label: dict[str, str]):
    """The printed name of a source, the number of comments behind it, whether that number is an estimate, and its
    standard error."""
    argument = by_id[source[0]]
    if source[1] is None:
        return f"{label[source[0]]} {argument.title}", size(argument), argument.estimated, argument.spread
    point = argument.points[source[1]]
    return f"{label[source[0]]}.{source[1] + 1} {point.title}", size(point), point.estimated, point.spread


def rows(answers: list[Answer], arguments: list[Argument]) -> list[Row]:
    """Every answered point, most widely made first."""
    label = _labels(arguments)
    by_id = {a.argument_id: a for a in arguments}
    rank = {a.argument_id: n for n, a in enumerate(ranked(arguments))}
    out = []
    for source, passages in _by_source(answers).items():
        name, comments, estimated, spread = _source_label(source, by_id, label)
        out.append(Row(source, name, comments, Counter(a.disposition for a in passages), estimated, spread))
    return sorted(out, key=lambda row: (-row.comments, rank[row.source[0]], -1 if row.source[1] is None else row.source[1]))


def accepted_rows(answered: list[Row]) -> list[Row]:
    return [row for row in answered if row.accepted]


def rejected_rows(answered: list[Row], threshold: int = MANY) -> list[Row]:
    """Points made in at least threshold comments that the agency did not accept."""
    return [row for row in answered if row.rejected and row.comments >= threshold]


def stats(answers: list[Answer], arguments: list[Argument], threshold: int = MANY) -> dict[str, int]:
    answered = rows(answers, arguments)
    return {
        "agency_points": sum(len(a.points) for a in answers),
        "agency_points_matched": sum(bool(sources) for a in answers for _, sources in a.points),
        "points_answered": len(answered),
        "accepted": len(accepted_rows(answered)),
        "widely_made_not_accepted": len(rejected_rows(answered, threshold)),
    }


def selected(answers: list[Answer], arguments: list[Argument], threshold: int = MANY, floor: int = 1) -> set[str]:
    """The arguments a finished rule's summary covers: made in at least threshold comments, or answered by the agency
    and made in at least floor comments."""
    answered = {source[0] for answer in answers for source in answer.sources}
    return {a.argument_id for a in ranked(arguments)
            if size(a) >= threshold or (a.argument_id in answered and size(a) >= floor)}


def selected_points(answers: list[Answer], arguments: list[Argument], threshold: int = MANY,
                    floor: int = 1) -> dict[str, set[int]]:
    """For each argument, the points a finished rule's summary covers: made in at least threshold comments, or answered
    and made in at least floor comments."""
    answered = {source for answer in answers for source in answer.sources}
    return {a.argument_id: {k for k, point in enumerate(a.points)
                            if size(point) >= threshold or ((a.argument_id, k) in answered and size(point) >= floor)}
            for a in ranked(arguments)}


def _table(shown: list[Row]) -> list[str]:
    return (["| Point | Comments | The agency's answer |", "|---|---|---|"]
            + [f"| {row.label} | {amount(row.comments, row.estimated, row.spread)} | {row.answer} |"
               for row in shown] + [""])


def _more(n: int, detail_name: str) -> str:
    return f"{n} more {'is' if n == 1 else 'are'} in [{detail_name}]({detail_name})."


def render_summary(answers: list[Answer], arguments: list[Argument], detail_name: str, threshold: int = MANY) -> list[str]:
    """The short section for the summary: what the agency accepted, and the widely made points it did not accept."""
    answered = rows(answers, arguments)
    accepted, rejected = accepted_rows(answered), rejected_rows(answered, threshold)
    out = ["## What the agency answered", "",
           "The final rule has been published. Below are the points the agency accepted, and the most widely made points "
           "it did not accept. A model matched the agency's answers to the points and read each answer, so a row can be "
           "wrong, and a point that is not listed may still have been answered. Every matched answer, in the agency's own "
           f"words, is in [{detail_name}]({detail_name}).", ""]
    out += ["### Accepted, in full or in part", ""]
    if accepted:
        out += _table(accepted[:ACCEPTED_SHOWN])
        if len(accepted) > ACCEPTED_SHOWN:
            out += [_more(len(accepted) - ACCEPTED_SHOWN, detail_name), ""]
    else:
        out += ["No accepted point was matched.", ""]
    out += ["### Widely made, not accepted", "",
            f"Points made in at least {threshold} comments, most widely made first.", ""]
    if rejected:
        out += _table(rejected[:REJECTED_SHOWN])
        if len(rejected) > REJECTED_SHOWN:
            out += [_more(len(rejected) - REJECTED_SHOWN, detail_name), ""]
    else:
        out += ["None was matched.", ""]
    return out


def render_detail(title: str, answers: list[Answer], arguments: list[Argument]) -> str:
    """The full record: each answered point with the agency's account and reply, then what did not match."""
    label = _labels(arguments)
    by_id = {a.argument_id: a for a in arguments}
    grouped = _by_source(answers)
    out = [f"# What the agency answered: {title}", "",
           "For each point found in the comments: what the agency says commenters said, and its reply, quoted from the "
           "final rule. A model matched the agency's account to the points and labelled each reply (accepted, accepted in "
           "part, not accepted, noted without change). Neither was checked by hand.", ""]
    quoted: dict[int, str] = {}  # a reply is quoted once, under the first point it answers
    answered_arguments = set()
    for argument in ranked(arguments):
        sources = sorted((s for s in grouped if s[0] == argument.argument_id), key=lambda s: -1 if s[1] is None else s[1])
        if not sources:
            continue
        answered_arguments.add(argument.argument_id)
        out += [f"## {label[argument.argument_id]}. {argument.title}", "",
                f"*{argument.stance}; {count(size(argument), argument.estimated, spread=argument.spread)}*", "", argument.text, ""]
        for source in sources:
            name, comments, estimated, spread = _source_label(source, by_id, label)
            for answer in grouped[source]:
                account = " ".join(text for text, matched in answer.points if source in matched)
                kind = DISPOSITION.get(answer.disposition, "unclear")
                if id(answer) in quoted:
                    reply = f"quoted under {quoted[id(answer)]}"
                elif answer.response:
                    clipped = answer.response[:QUOTE_CHARS] + ("..." if len(answer.response) > QUOTE_CHARS else "")
                    reply = f"\"{clipped}\" ({answer.document_id})"
                    quoted[id(answer)] = name.split(" ", 1)[0]
                else:
                    reply = "the reply was not found in the text read"
                out.append(f"- **{name}** ({count(comments, estimated, spread=spread)}). The agency's account: {account} "
                           f"**Its answer ({kind}):** {reply}")
        out.append("")
    silent = [a for a in ranked(arguments) if a.argument_id not in answered_arguments]
    if silent:
        out += ["## Arguments with no matched answer", "",
                "No agency point was matched to these. The agency may still have answered them.", ""]
        out += [f"- {label[a.argument_id]}. {a.title} ({count(size(a), a.estimated, spread=a.spread)})" for a in silent] + [""]
    loose = [(text, answer) for answer in answers for text, matched in answer.points if not matched]
    if loose:
        out += ["## Agency points that matched nothing", "",
                "The agency says commenters made these points. Nothing found in the comments was matched to them.", ""]
        out += [f"- {text} ({DISPOSITION.get(answer.disposition, 'unclear')})" for text, answer in loose] + [""]
    return "\n".join(out)
