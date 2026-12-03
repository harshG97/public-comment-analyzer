from pca.evaluation.judge import Match
from pca.schemas import Argument, ReferenceClaim, RuleDocument, Sentence
from pca.steps import agency
from pca.steps.writer import render


def argument(n, title, claims, comments, unclustered=False):
    return Argument(argument_id=f"X-1::arg::{n}", docket_id="X-1", provision_id="general", title=title, text=f"{title}.",
                    stance="modify", claim_ids=claims, comment_ids=comments, counts_by_group={"individual": len(comments)},
                    unclustered=unclustered)


def point(n, part, summary, sentences, reply, disposition):
    return ReferenceClaim(claim_id=f"X-1::A::R::{n}.{part}", docket_id="X-1", source="agency", text="agency wording",
                          document_id="R", sentence_ids=sentences, response_sentence_ids=reply, summary=summary,
                          origin="public", disposition=disposition)


def make():
    arguments = [
        argument(1, "Longer deadline", ["a", "b"], ["k1", "k2", "k3"]),
        argument(2, "Keep the exemption", ["c"], ["k4"]),
        argument(3, "Add a helpline", ["d"], ["k5"]),
        argument(4, "", ["e"], ["k9"], unclustered=True),
    ]
    references = [
        point(1, 1, "The deadline is too short.", [1], [2, 3], "rejected"),
        point(1, 2, "Small firms should stay exempt.", [1], [2, 3], "rejected"),   # same passage, second point
        point(2, 1, "Fees should be waived.", [4], [5], "accepted"),
        point(3, 1, "Parts take months to arrive.", [6], [], "noted"),
    ]
    matches = [
        Match("X-1::A::R::1.1", same=["a", "zz"]),          # zz belongs to another source and is ignored
        Match("X-1::A::R::1.2", same=["c"]),
        Match("X-1::A::R::2.1", same=["e"]),                 # only a claim that fitted no argument
        Match("X-1::A::R::3.1", same=["b"], judged=False),   # an unjudged point counts as unmatched
    ]
    text = ["", "Commenters said the deadline is short.", "We disagree.", "Thirty days is enough.", "A fee comment.", "We agree.", "Parts."]
    rule = RuleDocument(document_id="R", docket_id="X-1", doc_type="Rule",
                        sentences=[Sentence(idx=i, start=0, end=len(t), text=t) for i, t in enumerate(text) if t])
    return arguments, references, matches, [rule]


def test_points_of_one_passage_share_an_answer_and_are_matched_through_claims():
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    assert len(answers) == 3  # three passages for four points
    first = answers[0]
    assert first.response == "We disagree. Thirty days is enough." and first.disposition == "rejected"
    assert first.points == [("The deadline is too short.", ["X-1::arg::1"]), ("Small firms should stay exempt.", ["X-1::arg::2"])]
    assert first.argument_ids == ["X-1::arg::1", "X-1::arg::2"]
    assert answers[1].argument_ids == [] and answers[2].argument_ids == [] and answers[2].response == ""
    assert agency.stats(answers, arguments, {"X-1::arg::1"}) == {
        "points": 4, "points_matched": 2, "arguments": 3, "answered": 2, "answered_not_in_summary": 1}


def test_the_summary_section_lists_every_answered_argument_and_says_whether_the_summary_covers_it():
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    lines = agency.render_summary(answers, arguments, {"X-1::arg::1"}, "report_agency.md", "report_arguments.md")
    text = "\n".join(lines)
    assert lines[0] == "## What the agency answered"
    assert "described 4 points" in text and "matched 2 of those points to 2 of the 3 arguments" in text
    assert "| A1. Longer deadline | 3 | not accepted | yes |" in lines
    assert "| A2. Keep the exemption | 1 | not accepted | no |" in lines
    assert "Add a helpline" not in text and 'Arguments marked "no"' in text
    report = render("Widget rule", [("Final rule", "Published")], [], [], arguments, "report_arguments.md", lines)
    assert "| Final rule | Published |" in report and "## What the agency answered" in report


def test_the_detail_file_quotes_each_reply_once_and_lists_what_did_not_match():
    arguments, references, matches, rules = make()
    detail = agency.render_detail("Widget rule", agency.build(references, matches, arguments, rules), arguments)
    assert detail.count('"We disagree. Thirty days is enough." (R)') == 1
    assert "**The agency's account:** The deadline is too short. **Its answer (not accepted):**" in detail
    assert "**The agency's account:** Small firms should stay exempt. **Its answer (not accepted):** quoted under A1" in detail
    assert "## Arguments with no matched answer" in detail and "- A3. Add a helpline (1 comment)" in detail
    assert "## Agency points that matched no argument" in detail
    assert "- Fees should be waived. (accepted)" in detail and "- Parts take months to arrive. (noted without change)" in detail


def test_an_open_rule_has_no_agency_section():
    arguments, _, _, rules = make()
    assert agency.build([], [], arguments, rules) == []
    report = render("Widget rule", [("Final rule", "Not in the data")], [], [], arguments, "report_arguments.md")
    assert "What the agency answered" not in report
