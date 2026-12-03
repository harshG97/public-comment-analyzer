"""For a finished rule: link what the agency answered to the arguments in the summary.

No model is called here. The inputs are the agency's own account of the comments, taken from the final rule
(Reference A, scripts/build_reference.py), and the judge's matches between those points and the readers' claims
(matches.jsonl, scripts/run_eval.py). The agency's text never reaches the writer, so the summary of the comments
is the same whether or not a final rule exists.
"""
from collections import Counter
from dataclasses import dataclass, field

from pca.schemas import Argument, ReferenceClaim, RuleDocument
from pca.steps.writer import _labels, ranked

# How the agency's reply is described. The label is a model's reading (reference extractor) and is not hand-checked.
DISPOSITION = {"accepted": "accepted", "partly_accepted": "accepted in part", "rejected": "not accepted",
               "noted": "noted without change", "unclear": "unclear"}
QUOTE_CHARS = 400


@dataclass
class Answer:
    """One passage of the final rule in which the agency describes a comment and answers it."""

    document_id: str
    disposition: str
    response: str  # the agency's reply, in its own words
    # The points the agency says commenters made: (one-line restatement, arguments the judge matched to it).
    points: list[tuple[str, list[str]]] = field(default_factory=list)

    @property
    def argument_ids(self) -> list[str]:
        return list(dict.fromkeys(i for _, ids in self.points for i in ids))


def build(references: list[ReferenceClaim], matches, arguments: list[Argument], rules: list[RuleDocument]) -> list[Answer]:
    """One Answer per passage of the final rule, in the rule's order.

    references: the agency points that were judged. matches: judge.Match objects for them. A point is matched to an
    argument when a claim the judge called the same sits in that argument.
    """
    argument_of = {c: a.argument_id for a in arguments if not a.unclustered for c in a.claim_ids}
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
        found = {argument_of[c] for c in (match.same if match else []) if c in argument_of}
        passages[key].points.append((reference.summary or reference.text, sorted(found, key=rank.get)))
    return list(passages.values())


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _by_argument(answers: list[Answer]) -> dict[str, list[Answer]]:
    grouped: dict[str, list[Answer]] = {}
    for answer in answers:
        for argument_id in answer.argument_ids:
            grouped.setdefault(argument_id, []).append(answer)
    return grouped


def stats(answers: list[Answer], arguments: list[Argument], cited: set[str]) -> dict[str, int]:
    answered = set(_by_argument(answers))
    return {
        "points": sum(len(a.points) for a in answers),
        "points_matched": sum(bool(ids) for a in answers for _, ids in a.points),
        "arguments": len(ranked(arguments)),
        "answered": len(answered),
        "answered_not_in_summary": len(answered - cited),
    }


def render_summary(answers: list[Answer], arguments: list[Argument], cited: set[str], detail_name: str,
                   appendix_name: str) -> list[str]:
    """The short section for the summary: one table row per argument the agency answered.

    cited: arguments that a kept statement of the summary cites.
    """
    label = _labels(arguments)
    grouped = _by_argument(answers)
    n = stats(answers, arguments, cited)
    out = ["## What the agency answered", "",
           f"The final rule has been published. In it the agency described {_count(n['points'], 'point')} from public comments "
           f"and answered them. Software matched {n['points_matched']} of those points to {n['answered']} of the "
           f"{_count(n['arguments'], 'argument')} found in the comments. A model made the matches and read the agency's "
           "answers, so both can be wrong, and an argument that is not listed here may still have been answered. "
           f"The agency's own words are in [{detail_name}]({detail_name}).", ""]
    if grouped:
        out += ["| Argument | Comments | The agency's answer | In the summary above |", "|---|---|---|---|"]
        for argument in ranked(arguments):
            passages = grouped.get(argument.argument_id)
            if not passages:
                continue
            kinds = Counter(DISPOSITION.get(a.disposition, "unclear") for a in passages)
            answer = ", ".join(kind if len(passages) == 1 else f"{kind} ({k})" for kind, k in kinds.most_common())
            out.append(f"| {label[argument.argument_id]}. {argument.title} | {len(argument.comment_ids)} | {answer} | "
                       f"{'yes' if argument.argument_id in cited else 'no'} |")
        out.append("")
        if n["answered_not_in_summary"]:
            out += [f"Arguments marked \"no\" were left out of the summary above to keep it short. They are in "
                    f"[{appendix_name}]({appendix_name}).", ""]
    return out


def render_detail(title: str, answers: list[Answer], arguments: list[Argument]) -> str:
    """The full record: each answered argument with the agency's account and reply, then what did not match."""
    label = _labels(arguments)
    grouped = _by_argument(answers)
    out = [f"# What the agency answered: {title}", "",
           "For each argument found in the comments: the points the agency says commenters made, and its reply, quoted "
           "from the final rule. A model matched the agency's points to the arguments and labelled each reply (accepted, "
           "accepted in part, not accepted, noted without change). Neither was checked by hand.", ""]
    quoted: dict[int, str] = {}  # a reply is quoted once, under the first argument it answers
    for argument in ranked(arguments):
        passages = grouped.get(argument.argument_id)
        if not passages:
            continue
        here = label[argument.argument_id]
        out += [f"## {here}. {argument.title}", "",
                f"*{argument.stance}; {_count(len(argument.comment_ids), 'comment')}*", "", argument.text, ""]
        for answer in passages:
            points = " ".join(text for text, ids in answer.points if argument.argument_id in ids)
            kind = DISPOSITION.get(answer.disposition, "unclear")
            if id(answer) in quoted:
                reply = f"quoted under {quoted[id(answer)]}"
            elif answer.response:
                clipped = answer.response[:QUOTE_CHARS] + ("..." if len(answer.response) > QUOTE_CHARS else "")
                reply = f"\"{clipped}\" ({answer.document_id})"
                quoted[id(answer)] = here
            else:
                reply = "the reply was not found in the text read"
            out.append(f"- **The agency's account:** {points} **Its answer ({kind}):** {reply}")
        out.append("")
    silent = [a for a in ranked(arguments) if a.argument_id not in grouped]
    if silent:
        out += ["## Arguments with no matched answer", "",
                "No agency point was matched to these. The agency may still have answered them.", ""]
        out += [f"- {label[a.argument_id]}. {a.title} ({_count(len(a.comment_ids), 'comment')})" for a in silent] + [""]
    loose = [(text, answer) for answer in answers for text, ids in answer.points if not ids]
    if loose:
        out += ["## Agency points that matched no argument", "",
                "The agency says commenters made these points. Nothing found in the comments was matched to them.", ""]
        out += [f"- {text} ({DISPOSITION.get(answer.disposition, 'unclear')})" for text, answer in loose] + [""]
    return "\n".join(out)
