"""Report check: every statement in the summary must be backed by the arguments it cites.

Code catches what code can: a statement that cites nothing, that contains a count or a quantity word the writer
was told not to use, or that cites both sides, so that its count would mix them. A statement that fails is left out
of the report and kept in its JSON file with the reason.

A second check by a model, which compared each statement with the arguments it cites, was tried and dropped: most of
its removals were wrong (EXPERIMENTS.md, entry 27).

One thing is corrected instead of removed. A statement that opens "Commenters said..." with a single comment behind
its sources is reworded to "A commenter said...". Removing it was tried first and cost a quarter of one report's
statements over a matter of grammar; the count beside the statement was right all along. The opposite slip,
"A commenter said..." over several comments, is corrected when the report is rendered (writer.agree).
"""
from __future__ import annotations

import re

from pca.schemas import Argument
from pca.steps.writer import Section, Statement, cited_points, comments_behind, describe

# A quantity word counts only when it is about who commented ("most commenters", "a majority of comments"),
# not when it is part of what they said ("exempt some products").
_QUANTITY = re.compile(
    r"\b(most|many|several|numerous|a few|few|some|a majority|a minority|the majority|half|dozens|hundreds|thousands)"
    r"\s+(of\s+(the\s+)?)?(commenters?|comments?|individuals?|respondents?|organi[sz]ations?|groups?|businesses|companies|"
    r"people|submissions?|others?|asked|said|argued|supported|opposed|urged|requested|stated|noted|raised|suggested|"
    r"wanted|recommended|objected|questioned|expressed|called|felt|believed)\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![A-Za-z])\d[\d,.]*")
# "Commenters said", "Other commenters asked", "Industry commenters urged": a plural opening followed by a verb whose
# form does not change with number, so the subject can be made singular without touching the rest of the sentence.
_PLURAL_OPENING = re.compile(
    r"^(?P<kind>Other |[A-Z][a-z]+ )?[Cc]ommenters (?P<verb>said|asked|supported|opposed|urged|noted|stated|argued|described|"
    r"warned|cited|raised|called|recommended|requested|welcomed|questioned|objected|suggested|wanted|expressed|added|"
    r"criticized|criticised|agreed|disagreed|proposed|emphasized|emphasised|claimed|pointed|sought|also)\b")

def sources_text(statement: Statement, by_id: dict[str, Argument]) -> list[str]:
    """What the statement cites, as text: each cited argument with only the points cited in it, or all of them."""
    return [describe(by_id[argument_id], only=points)
            for argument_id, points in cited_points(statement).items() if argument_id in by_id]


def code_problems(statement: Statement, by_id: dict[str, Argument]) -> list[str]:
    """Problems that need no model: no valid source, a quantity word, a number that is not in the cited sources,
    or sources on opposite sides. The count shown beside a statement is the union of the comments behind what it cites,
    so a statement that cites both sides would show the other side's comments as its own."""
    cited = sources_text(statement, by_id)
    if not cited:
        return ["cites no argument"]
    problems = []
    word = _QUANTITY.search(statement.text)
    if word:
        problems.append(f"states a quantity of commenters ('{word.group(0).lower()}')")
    source = " ".join(cited)
    known = {n.rstrip(".,") for n in _NUMBER.findall(source)}
    for number in _NUMBER.findall(statement.text):
        if number.rstrip(".,") not in known:
            problems.append(f"contains the number {number.rstrip('.,')}, which is not in the arguments it cites")
    stances = {by_id[argument_id].stance for argument_id, _ in statement.sources if argument_id in by_id}
    if {"support", "oppose"} <= stances:
        problems.append("cites arguments on opposite sides, so its count would mix them")
    return problems


def singular(statement: Statement, by_id: dict[str, Argument]) -> bool:
    """Reword "Commenters said..." to "A commenter said..." when one comment is behind the sources. True if it changed."""
    if comments_behind(statement, by_id) != 1:
        return False
    match = _PLURAL_OPENING.match(statement.text)
    if not match:
        return False
    kind = (match.group("kind") or "").strip()
    if kind == "Other":
        subject = "Another commenter"
    elif kind:
        subject = f"{'An' if kind[0] in 'AEIOU' else 'A'} {kind.lower()} commenter"
    else:
        subject = "A commenter"
    statement.text = f"{subject} {match.group('verb')}" + statement.text[match.end():]
    return True


def all_statements(sections: list[Section]) -> list[Statement]:
    return [statement for section in sections for statement in section.statements]


def apply_code_check(sections: list[Section], by_id: dict[str, Argument]) -> int:
    """Run the code checks on every statement. Returns how many statements were reworded to the singular."""
    reworded = 0
    for statement in all_statements(sections):
        reworded += singular(statement, by_id)
        statement.problems = code_problems(statement, by_id)
    return reworded
