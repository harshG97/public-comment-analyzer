from pca.llm import SONNET, Result
from pca.schemas import Argument, Point
from pca.steps import report_check
from pca.steps.writer import (SENTIMENTS, Section, Statement, build_request, commenter_tags, comments_behind, describe, parse,
                              parse_sentiment, ranked, render, render_appendix, sentiment_request)


def argument(n, title, text, comments, stance="oppose", groups=None, points=(), unclustered=False):
    return Argument(argument_id=f"X-1::arg::1.{n}", docket_id="X-1", provision_id="general", title=title, text=text,
                    stance=stance, claim_ids=[f"c{n}"], comment_ids=comments, counts_by_group=groups or {"individual": len(comments)},
                    points=[Point(title=t, text=x, claim_ids=[f"c{n}"], comment_ids=comments[:1]) for t, x in points],
                    unclustered=unclustered)


def make():
    return [
        argument(1, "Keep the exemption", "The small-firm exemption should stay.", ["k1"], "support"),
        argument(2, "Longer deadline", "The 30-day deadline should be extended to 90 days.", ["k1", "k2", "k3"], "modify",
                 {"industry": 2, "individual": 1}, [("Parts take months", "Replacement parts take months to arrive.")]),
        argument(3, "", "A stray claim.", ["k9"], unclustered=True),
    ]


def test_the_writer_sees_arguments_ranked_and_without_counts():
    arguments = make()
    assert [a.title for a in ranked(arguments)] == ["Longer deadline", "Keep the exemption"]  # the unclustered one is left out
    text = describe(arguments[1])
    assert text.startswith("Longer deadline: The 30-day deadline should be extended to 90 days.")
    assert "made by: industry, individual" in text and "- Parts take months: Replacement parts take months to arrive. (one commenter)" in text
    assert " 2 " not in text and "3 comment" not in text  # kinds of commenter are named, never counted
    assert describe(arguments[0]).endswith("made by: individual; one commenter")  # the only quantity the writer is told
    request, shown = build_request(arguments, "sections", "Widget safety (X)", "Timing")
    assert request.model == SONNET and request.purpose == "writer_sections" and request.model_defaults
    assert request.user.startswith("RULE: Widget safety (X)\nTOPIC: Timing\n\nReturn the sections")
    assert "[1] Longer deadline:" in request.user and "   [1.1] Parts take months:" in request.user
    # the selective style marks single-commenter sources; the complete style also tags them, same comment same tag
    assert "arrive. (one commenter)" in request.user and "made by: individual; one commenter" in request.user and "c1" not in request.user
    assert "Cover every argument that more than one commenter made." in request.user
    complete, _ = build_request(arguments, "sections", "Widget safety (X)", "Timing", style="complete")
    assert commenter_tags(shown) == {"k1": "c1"} and complete.system != request.system
    assert "arrive. (one commenter, c1)" in complete.user and "made by: individual; one commenter, c1" in complete.user
    assert [a.title for a in shown] == ["Longer deadline", "Keep the exemption"]
    assert build_request([arguments[2]], "overview") is None


def test_statements_are_mapped_back_to_arguments():
    arguments = make()
    _, shown = build_request(arguments, "sections")
    reply = {"sections": [{"heading": "Timing", "statements": [
        {"text": "Commenters asked for a  90-day deadline.", "sources": ["1", "1", "7", "1.1", "1.9", "x"]},
        {"text": " ", "sources": ["1"]}]}, {"heading": "Empty", "statements": []}]}
    sections = parse(Result("k", reply), "sections", shown)
    assert len(sections) == 1 and sections[0].heading == "Timing"
    assert sections[0].statements[0].text == "Commenters asked for a 90-day deadline."
    first = sections[0].statements[0]
    assert first.sources == [("X-1::arg::1.2", None), ("X-1::arg::1.2", 0)]  # 7, 1.9 and x point at nothing and are dropped
    assert first.argument_ids == ["X-1::arg::1.2"]
    overview = parse(Result("k", {"statements": [{"text": "Commenters disagreed.", "sources": ["1", "2"]}]}), "overview", shown)
    assert overview[0].heading == "" and overview[0].statements[0].argument_ids == ["X-1::arg::1.2", "X-1::arg::1.1"]
    assert parse(None, "overview", shown) == []


def test_code_check_catches_missing_sources_quantities_and_new_numbers():
    by_id = {a.argument_id: a for a in make()}
    ok = Statement("Industry commenters asked that the 30-day deadline be extended to 90 days.", [("X-1::arg::1.2", None)])
    assert report_check.code_problems(ok, by_id) == []
    assert report_check.code_problems(Statement("Commenters want more time.", []), by_id) == ["cites no argument"]
    assert report_check.code_problems(Statement("Commenters want more time.", [("nope", None)]), by_id) == ["cites no argument"]
    many = report_check.code_problems(Statement("Most commenters want more time.", [("X-1::arg::1.2", None)]), by_id)
    assert many == ["states a quantity of commenters ('most commenters')"]
    number = report_check.code_problems(Statement("Commenters asked for 120 days.", [("X-1::arg::1.2", None)]), by_id)
    assert number == ["contains the number 120, which is not in the arguments it cites"]
    # a quantity word that is part of what commenters said is fine
    assert report_check.code_problems(Statement("Commenters asked to exempt some products.", [("X-1::arg::1.2", None)]), by_id) == []
    alone = report_check.code_problems(Statement("Commenters want more time, and some asked for less.", [("X-1::arg::1.2", None)]), by_id)
    assert alone == ["states a quantity of commenters ('some asked')"]
    # a tag must not leak into the text
    assert report_check.code_problems(Statement("A commenter (c1) said parts take months.", [("X-1::arg::1.2", 0)]), by_id) == [
        "contains a commenter tag, which is for the writer only"]


def test_a_plural_opening_with_one_comment_behind_it_is_reworded_not_removed():
    by_id = {a.argument_id: a for a in make()}
    one = [("X-1::arg::1.2", 0)]  # a point with one comment behind it
    cases = {"Commenters said parts take months.": "A commenter said parts take months.",
             "Other commenters asked for spare parts.": "Another commenter asked for spare parts.",
             "Industry commenters urged a longer deadline.": "An industry commenter urged a longer deadline.",
             "Commenters support the rule.": "Commenters support the rule.",          # present tense: left alone
             "A commenter said parts take months.": "A commenter said parts take months."}
    for before, after in cases.items():
        statement = Statement(before, list(one))
        assert report_check.singular(statement, by_id) == (before != after) and statement.text == after
    several = Statement("Commenters said the deadline is short.", [("X-1::arg::1.2", None)])  # three comments: untouched
    assert not report_check.singular(several, by_id) and several.text.startswith("Commenters")
    sections = [Section("Timing", [Statement("Commenters said parts take months.", list(one)), several])]
    assert report_check.apply_code_check(sections, by_id) == 1
    assert sections[0].statements[0].text.startswith("A commenter") and sections[0].statements[0].problems == []


def test_model_check_sees_only_the_cited_arguments_and_marks_failures():
    arguments = make()
    by_id = {a.argument_id: a for a in arguments}
    sections = [Section("Timing", [Statement("A commenter said parts take months.", [("X-1::arg::1.2", 0)]),
                                   Statement("Most commenters agree.", [("X-1::arg::1.2", None)]),
                                   Statement("A commenter said the rule is illegal.", [("X-1::arg::1.1", None)])])]
    report_check.apply_code_check(sections, by_id)
    prepared = report_check.build_requests(sections, by_id, "Widget safety (X)")
    request, chunk = prepared[0]
    assert len(chunk) == 2  # the statement that failed the code check is not sent
    assert "[2] A commenter said the rule is illegal." in request.user and "(a) Keep the exemption:" in request.user
    assert request.context == "" and request.user.count("Longer deadline") == 1  # each statement gets only its own sources
    assert "- Parts take months:" in request.user and "c1" not in request.user  # the check is not shown the tags
    unchecked = report_check.apply_model_check(prepared, {request.key: Result(request.key, {"verdicts": [
        {"statement": 2, "label": "not_supported", "reason": "No argument says the rule is illegal."}]})})
    assert unchecked == 1  # statement 1 got no verdict: it is kept, and counted
    assert sections[0].statements[0].problems == []
    assert sections[0].statements[2].problems == ["not supported by the arguments it cites: No argument says the rule is illegal."]


def test_the_report_fills_in_counts_and_leaves_out_what_was_removed():
    arguments = make()
    by_id = {a.argument_id: a for a in arguments}
    good = Statement("Commenters asked for a longer deadline, and one group wants the exemption kept.",
                     [("X-1::arg::1.2", None), ("X-1::arg::1.1", None)])
    bad = Statement("Most commenters agree.", [("X-1::arg::1.2", None)], ["states a quantity of commenters ('most commenters')"])
    narrow = Statement("A commenter said parts take months to arrive.", [("X-1::arg::1.2", 0)])
    assert comments_behind(good, by_id) == 3  # k1 is behind both arguments and is counted once
    assert comments_behind(narrow, by_id) == 1  # a statement about one point shows that point's count, not the argument's
    report = render("Widget safety", [("Claims extracted", "3")], [Section("", [good])], [("", [Section("Timing", [good, bad, narrow])])],
                    arguments, "report_arguments.md")
    assert "# Summary of public comments: Widget safety" in report and "| Claims extracted | 3 |" in report
    assert "## At a glance" in report and "[report_arguments.md](report_arguments.md)" in report
    assert "*(3 comments; A1, A2)*" in report and "## Timing" in report and "## Arguments" not in report
    assert "A commenter said parts take months to arrive. *(1 comment; A1.1)*" in report
    assert "Most commenters agree." not in report and "removed" not in report.lower()  # dropped without a section of its own
    assert "Overall sentiment" not in report
    with_mood = render("Widget safety", [], [Section("", [good])], [], arguments, sentiment="in favour")
    assert "## Overall sentiment\n\n**In favour.** This is a model's reading of the comments as a whole.\n\n## At a glance" in with_mood
    appendix = render_appendix("Widget safety", arguments, lambda a: ("We need more time.", "k1"))
    assert "## A1. Longer deadline" in appendix and "*modify; 3 comments: 2 industry, 1 individual*" in appendix
    assert "- **A1.1 Parts take months** (1): Replacement parts take months to arrive." in appendix
    assert '> "We need more time." (k1)' in appendix and "## Claims that fitted no argument" in appendix


def test_the_sentiment_call_sees_counts_and_returns_one_of_three_labels():
    arguments = make()
    request = sentiment_request(arguments, "2 modify, 1 support", "Widget safety (X)")
    assert request.purpose == "writer_sentiment" and request.schema["properties"]["sentiment"]["enum"] == SENTIMENTS
    assert request.user.startswith("RULE: Widget safety (X)\nCOMMENTS BY MAIN STANCE: 2 modify, 1 support\n\nARGUMENTS")
    assert "[1] (modify; 3 comments) Longer deadline:" in request.user and "[2] (support; 1 comment) Keep the exemption:" in request.user
    assert "A stray claim" not in request.user and sentiment_request([arguments[2]], "") is None
    assert parse_sentiment(Result(key="k", data={"sentiment": "against", "reason": " Most  oppose. "})) == ("against", "Most oppose.")
    assert parse_sentiment(Result(key="k", data={"sentiment": "mixed", "reason": ""})) is None
    assert parse_sentiment(None) is None and parse_sentiment(Result(key="k", data=None, error="x")) is None


def test_a_writer_given_chosen_arguments_is_told_to_cover_each_one():
    arguments = make()
    usual, _ = build_request(arguments, "sections", "Widget safety (X)")
    chosen, shown = build_request(arguments[:1], "sections", "Widget safety (X)", chosen=True)
    assert "Cover every argument that more than one commenter made." in usual.user
    assert "Every argument in this list was chosen for the summary. Cover each one." in chosen.user
    assert [a.title for a in shown] == ["Keep the exemption"] and chosen.system == usual.system
    overview, _ = build_request(arguments, "overview", chosen=True)  # the overview is the same either way
    assert overview.user == build_request(arguments, "overview")[0].user


def test_only_the_chosen_points_are_listed_and_can_be_cited():
    arguments = make()
    wide = arguments[1].model_copy(update={"points": arguments[1].points * 3})  # three points, numbered 1.1 to 1.3
    request, shown = build_request([wide], "sections", chosen=True, points={wide.argument_id: {0, 2}})
    assert "[1.1] Parts take months" in request.user and "[1.3] Parts take months" in request.user and "[1.2]" not in request.user
    assert "their numbers can skip" in request.user
    result = Result(key="k", data={"sections": [{"heading": "Timing", "statements": [
        {"text": "A commenter said parts take months.", "sources": ["1.3"]},
        {"text": "A commenter said something that was not listed.", "sources": ["1.2"]}]}]})
    kept, dropped = parse(result, "sections", shown, {wide.argument_id: {0, 2}})[0].statements
    assert kept.sources == [(wide.argument_id, 2)] and dropped.sources == []  # a point that was not listed cannot be cited
    assert parse(result, "sections", shown)[0].statements[1].sources == [(wide.argument_id, 1)]  # without a choice, any shown point can
    none, _ = build_request([wide], "sections", chosen=True, points={})
    assert "[1] Longer deadline" in none.user and "[1.1]" not in none.user  # an argument with no chosen point still appears


def test_points_chosen_by_the_caller_are_all_listed_however_many():
    arguments = make()
    wide = arguments[1].model_copy(update={"points": arguments[1].points * 20})
    usual, _ = build_request([wide], "sections")
    chosen, shown = build_request([wide], "sections", chosen=True, points={wide.argument_id: set(range(20))})
    assert "[1.12]" in usual.user and "[1.13]" not in usual.user  # the writer's own view stops at twelve points
    assert "[1.20]" in chosen.user
    result = Result(key="k", data={"sections": [{"heading": "h", "statements": [{"text": "A commenter said so.", "sources": ["1.20"]}]}]})
    assert parse(result, "sections", shown, {wide.argument_id: set(range(20))})[0].statements[0].sources == [(wide.argument_id, 19)]


def test_a_statement_that_cites_both_sides_is_removed():
    arguments = make()  # argument 1.1 supports, 1.2 asks for a change
    against = arguments[0].model_copy(update={"argument_id": "X-1::arg::1.9", "stance": "oppose", "comment_ids": ["k5", "k6"]})
    by_id = {a.argument_id: a for a in arguments + [against]}
    both = Statement("Commenters supported the exemption, the opposite of those who opposed it.",
                     [("X-1::arg::1.1", None), ("X-1::arg::1.9", None)])
    assert report_check.code_problems(both, by_id) == ["cites arguments on opposite sides, so its count would mix them"]
    change = Statement("Commenters supported the exemption and asked for more time.", [("X-1::arg::1.1", None), ("X-1::arg::1.2", None)])
    assert report_check.code_problems(change, by_id) == []  # support beside a request for a change is not two sides


def test_a_statement_over_several_comments_does_not_open_with_a_commenter():
    from pca.steps.writer import agree

    assert agree("A commenter said the fee is too high.", 14) == "Commenters said the fee is too high."
    assert agree("A commenter's letter asked for more time.", 2) == "Commenters' letter asked for more time."
    assert agree("A commenter said the fee is too high.", 1) == "A commenter said the fee is too high."
    assert agree("Commenters said the fee is too high.", 5) == "Commenters said the fee is too high."
