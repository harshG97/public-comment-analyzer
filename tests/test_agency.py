from pca.evaluation.judge import Match
from pca.schemas import Argument, Point, ReferenceClaim, RuleDocument, Sentence
from pca.steps import agency
from pca.steps.writer import render


def argument(n, title, comments, points=(), claims=(), unclustered=False):
    """points: (title, claim IDs, comment IDs)."""
    made = [Point(title=t, text=f"{t}.", claim_ids=c, comment_ids=k) for t, c, k in points]
    return Argument(argument_id=f"X-1::arg::{n}", docket_id="X-1", provision_id="general", title=title, text=f"{title}.",
                    stance="modify", claim_ids=[c for p in made for c in p.claim_ids] + list(claims), comment_ids=comments,
                    counts_by_group={"individual": len(comments)}, points=made, unclustered=unclustered)


def agency_point(n, part, summary, sentences, reply, disposition):
    return ReferenceClaim(claim_id=f"X-1::A::R::{n}.{part}", docket_id="X-1", source="agency", text="agency wording",
                          document_id="R", sentence_ids=sentences, response_sentence_ids=reply, summary=summary,
                          origin="public", disposition=disposition)


def make():
    arguments = [
        argument(1, "Longer deadline", ["k1", "k2", "k3"],
                 [("Thirty days is too short", ["a"], ["k1", "k2", "k3"]), ("Parts take months", ["b"], ["k1"])]),
        argument(2, "Keep the exemption", ["k4", "k5"], [("Small firms cannot comply", ["c"], ["k4", "k5"])]),
        argument(3, "Add a helpline", ["k6"], [("A phone line would help", ["d"], ["k6"])]),
        argument(4, "Waive the fee", ["k7"], [("The fee is a barrier", ["f"], ["k7"])]),
        argument(5, "", ["k9"], claims=["e"], unclustered=True),
    ]
    references = [
        agency_point(1, 1, "The deadline is too short.", [1], [2, 3], "rejected"),
        agency_point(1, 2, "Small firms should stay exempt.", [1], [2, 3], "rejected"),  # same passage, second point
        agency_point(2, 1, "Fees should be waived.", [4], [5], "partly_accepted"),
        agency_point(3, 1, "Parts take months to arrive.", [6], [], "rejected"),
        agency_point(4, 1, "A stray point.", [7], [], "accepted"),
        agency_point(5, 1, "An unjudged point.", [8], [], "noted"),
    ]
    matches = [
        Match("X-1::A::R::1.1", same=["a", "zz"]),          # zz belongs to another source and is ignored
        Match("X-1::A::R::1.2", same=["c"]),
        Match("X-1::A::R::2.1", same=["f"]),
        Match("X-1::A::R::3.1", same=["b"]),
        Match("X-1::A::R::4.1", same=["e"]),                 # only a claim that fitted no argument
        Match("X-1::A::R::5.1", same=["d"], judged=False),   # an unjudged point counts as unmatched
    ]
    text = ["", "Commenters said the deadline is short.", "We disagree.", "Thirty days is enough.", "A fee comment.", "We agree in part."]
    rule = RuleDocument(document_id="R", docket_id="X-1", doc_type="Rule",
                        sentences=[Sentence(idx=i, start=0, end=len(t), text=t) for i, t in enumerate(text) if t])
    return arguments, references, matches, [rule]


def test_agency_points_are_matched_to_commenters_points_through_claims():
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    assert len(answers) == 5  # five passages for six agency points
    first = answers[0]
    assert first.response == "We disagree. Thirty days is enough." and first.disposition == "rejected"
    assert first.points == [("The deadline is too short.", [("X-1::arg::1", 0)]), ("Small firms should stay exempt.", [("X-1::arg::2", 0)])]
    assert answers[3].sources == [] and answers[4].sources == [] and answers[2].response == ""
    assert agency.stats(answers, arguments) == {
        "agency_points": 6, "agency_points_matched": 4, "points_answered": 4, "accepted": 1, "widely_made_not_accepted": 2}


def test_the_summary_shows_what_was_accepted_and_the_widely_made_points_that_were_not():
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    lines = agency.render_summary(answers, arguments, "report_agency.md")
    text = "\n".join(lines)
    assert lines[0] == "## What the agency answered"
    accepted, rejected = text.split("### Widely made, not accepted")
    assert "| A4.1 The fee is a barrier | 1 | accepted in part |" in accepted  # accepted points are shown whatever their count
    assert "| A1.1 Thirty days is too short | 3 | not accepted |" in rejected and "| A2.1 Small firms cannot comply | 2 | not accepted |" in rejected
    assert rejected.index("A1.1") < rejected.index("A2.1")       # most widely made first
    assert "Parts take months" not in text                      # not accepted, but made in one comment only
    assert "helpline" not in text and "phone line" not in text  # never matched to an answer
    report = render("Widget rule", [("Final rule", "Published")], [], [], arguments, "report_arguments.md", lines)
    assert "| Final rule | Published |" in report and "## What the agency answered" in report


def test_long_lists_are_cut_and_empty_ones_say_so(monkeypatch):
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    monkeypatch.setattr(agency, "REJECTED_SHOWN", 1)
    text = "\n".join(agency.render_summary(answers, arguments, "report_agency.md"))
    assert "A1.1 Thirty days" in text and "A2.1 Small firms" not in text and "1 more is in [report_agency.md]" in text
    none = "\n".join(agency.render_summary([], arguments, "report_agency.md"))
    assert "No accepted point was matched." in none and "None was matched." in none


def test_a_point_with_mixed_answers_counts_as_accepted_and_shows_both():
    row = agency.Row(("X", 0), "A1.1 x", 4, agency.Counter({"rejected": 2, "accepted": 1}))
    assert row.accepted and not row.rejected and row.answer == "not accepted (2), accepted (1)"
    assert agency.Row(("X", 0), "A1.1 x", 4, agency.Counter({"noted": 1})).answer == "noted without change"


def test_the_detail_file_quotes_each_reply_once_and_lists_what_did_not_match():
    arguments, references, matches, rules = make()
    detail = agency.render_detail("Widget rule", agency.build(references, matches, arguments, rules), arguments)
    assert detail.count('"We disagree. Thirty days is enough." (R)') == 1
    assert "- **A1.1 Thirty days is too short** (3 comments). The agency's account: The deadline is too short. **Its answer (not accepted):**" in detail
    assert "**A2.1 Small firms cannot comply** (2 comments). The agency's account: Small firms should stay exempt. **Its answer (not accepted):** quoted under A1.1" in detail
    assert "**A1.2 Parts take months** (1 comment)" in detail and "the reply was not found in the text read" in detail
    assert "## Arguments with no matched answer" in detail and "- A3. Add a helpline (1 comment)" in detail
    assert "## Agency points that matched nothing" in detail
    assert "- A stray point. (accepted)" in detail and "- An unjudged point. (noted without change)" in detail


def test_an_open_rule_has_no_agency_section():
    arguments, _, _, rules = make()
    assert agency.build([], [], arguments, rules) == []
    report = render("Widget rule", [("Final rule", "Not in the data")], [], [], arguments, "report_arguments.md")
    assert "What the agency answered" not in report


def test_a_finished_rule_covers_widely_made_arguments_and_those_the_agency_answered():
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    # 1 and 2 are made in several comments; 4 is from one comment but answered; 3 is from one comment and unanswered
    assert agency.selected(answers, arguments) == {"X-1::arg::1", "X-1::arg::2", "X-1::arg::4"}
    assert agency.selected([], arguments) == {"X-1::arg::1", "X-1::arg::2"}


def test_a_finished_rule_lists_only_points_that_are_widely_made_or_answered():
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    kept = agency.selected_points(answers, arguments)
    assert kept["X-1::arg::1"] == {0, 1}   # point 0 is made in three comments; point 1 in one, but the agency answered it
    assert kept["X-1::arg::3"] == set()    # one comment, never matched to an answer
    assert agency.selected_points([], arguments)["X-1::arg::1"] == {0}


def test_widely_made_rises_with_the_size_of_the_docket():
    assert [agency.many(n) for n in (8, 40, 41, 140, 1000)] == [2, 2, 3, 7, 50]
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    # with a bar of 3 comments, argument 2 (two comments) stays only because the agency answered it
    assert agency.selected(answers, arguments, 3) == {"X-1::arg::1", "X-1::arg::2", "X-1::arg::4"}
    assert agency.selected([], arguments, 3) == {"X-1::arg::1"}
    text = "\n".join(agency.render_summary(answers, arguments, "report_agency.md", 3))
    assert "Points made in at least 3 comments" in text and "A1.1 Thirty days" in text and "A2.1 Small firms" not in text


def test_answered_arguments_and_points_need_one_percent_of_comments_in_a_large_docket():
    assert [agency.answered_floor(n) for n in (8, 140, 199, 200, 21_947)] == [1, 1, 1, 2, 219]
    arguments, references, matches, rules = make()
    answers = agency.build(references, matches, arguments, rules)
    # with a floor of 3, argument 2 (two comments, answered) and point 1.2 (one comment, answered) drop out
    assert agency.selected(answers, arguments, 3, floor=3) == {"X-1::arg::1"}
    assert agency.selected_points(answers, arguments, 3, floor=3)["X-1::arg::1"] == {0}
    assert agency.selected(answers, arguments, 3, floor=1) == agency.selected(answers, arguments, 3)  # floor 1: as before
