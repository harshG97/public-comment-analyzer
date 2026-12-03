from pca.schemas import Argument, Comment, Docket, Point, Segment
from pca.steps import sampling
from pca.steps.agency import selected
from pca.steps.writer import Section, Statement, describe, ranked, render, render_appendix
from pca.text import split_sentences

LETTER = ("I am writing to oppose this proposed rule because it would harm students and universities across the country. "
          "International students contribute billions of dollars to local economies every year, and many of them stay "
          "to start companies that employ American workers. The fee is far higher than the cost of administering the "
          "program, the agency has not shown evidence of fraud on the scale it describes, and smaller colleges would be "
          "unable to pay it at all. Please withdraw the rule and keep practical training open to every eligible graduate.")


def comment(n, text, attachment=False):
    segments = [Segment(kind="attachment" if attachment else "typed", name="x", start=0, end=len(text))]
    return Comment(comment_id=f"X-{n:04d}", docket_id="X", text=text, sentences=split_sentences(text), segments=segments)


def make():
    comments = [comment(i, f"Dear agency, my name is Person {i}. " + LETTER) for i in range(1, 6)]   # a form letter, 5 copies
    comments.append(comment(6, "Our association submits the attached letter. " + "We ask for a longer phase-in period. " * 40, True))
    comments.append(comment(7, "I strongly disagree with the fee for these reasons. " * 80))              # long typed, over 3,000 characters
    comments += [comment(i, f"Comment number {i} says the fee of {i} dollars is far too high for a student.") for i in range(8, 28)]
    return Docket(docket_id="X", agency="X", comments=comments)


def test_a_docket_under_the_threshold_is_read_in_full():
    docket = make()
    plan = sampling.make_plan(docket, threshold=100.0)
    assert not plan.sampled and plan.read == plan.sonnet == [c.comment_id for c in docket.comments]
    assert plan.weights.of(["X-0001", "X-0008"]) == 2 and not plan.weights.estimated


def test_a_sampled_docket_reads_letters_attachments_long_comments_and_a_sample():
    docket = make()
    plan = sampling.make_plan(docket, sample_size=5, force=True)
    assert plan.sampled and plan.groups == {"X-0001": [f"X-{i:04d}" for i in range(1, 6)]}
    assert plan.parts == {"form letters": [5, 1], "attachments": [1, 1], "long typed": [1, 1], "short typed": [20, 5]}
    assert plan.sonnet == ["X-0001", "X-0006"]                     # the letter's copy and the attachment, by both readers
    sample = [i for i in plan.read if i not in ("X-0001", "X-0006", "X-0007")]
    assert len(sample) == 5 and set(sample) == plan.weights.estimated
    assert plan.weights.weight["X-0001"] == 5 and all(plan.weights.weight[i] == 4 for i in sample)
    assert plan.weights.of(["X-0001", "X-0006", sample[0]]) == 5 + 1 + 4 and plan.weights.is_estimate([sample[0]])
    assert sampling.make_plan(docket, sample_size=5, force=True).read == plan.read            # the same docket, the same sample
    assert sampling.make_plan(docket, sample_size=5, force=True, seed="b").read != plan.read
    assert "a random 5 of 20 short typed comments" in plan.describe()


def test_a_plan_survives_saving(tmp_path):
    plan = sampling.make_plan(make(), sample_size=5, force=True)
    plan.save(tmp_path / "plan.json")
    again = sampling.Plan.load(tmp_path / "plan.json")
    assert again.read == plan.read and again.weights.weight == plan.weights.weight and again.weights.estimated == plan.weights.estimated


def test_estimates_are_rounded_and_marked():
    assert [sampling.rounded(n) for n in (16232, 238, 37.4, 1)] == [16000, 240, 37, 1]
    assert sampling.count(1, False) == "1 comment" and sampling.count(3, False) == "3 comments"
    assert sampling.count(16232.4, True) == "about 16,000 comments"


def argument(n, comments, points=(), stance="oppose"):
    return Argument(argument_id=f"X::arg::{n}", docket_id="X", provision_id="general", title=f"Argument {n}", text=f"Text {n}.",
                    stance=stance, claim_ids=[f"c{n}"], comment_ids=comments, counts_by_group={"individual": len(comments)},
                    points=[Point(title=f"Point {n}.{k}", text="p.", claim_ids=[f"c{n}"], comment_ids=c) for k, c in enumerate(points)])


def test_weights_change_ranking_counts_and_the_one_commenter_mark():
    weights = sampling.Weights({"L": 500.0, "S": 40.0}, {"S"})
    arguments = [argument(1, ["a", "b", "c"]), argument(2, ["L"], [["L"]]), argument(3, ["S"], [["S"]])]
    assert "one commenter" in describe(arguments[1]) and [a.argument_id[-1] for a in ranked(arguments)] == ["1", "2", "3"]
    sampling.apply(arguments, weights, {"L": "individual", "S": "individual"})
    assert [a.argument_id[-1] for a in ranked(arguments)] == ["2", "3", "1"]  # the letter stands for 500 comments
    assert "one commenter" not in describe(arguments[1]) and "one commenter" not in describe(arguments[2])
    assert arguments[1].weight == 500 and not arguments[1].estimated and arguments[2].estimated
    assert selected([], arguments, threshold=10) == {"X::arg::2", "X::arg::3"}
    statement = Statement("Commenters oppose the fee.", [("X::arg::2", None), ("X::arg::3", 0)])
    report = render("Fee rule", [], [], [("", [Section("Fees", [statement])])], arguments, weights=weights)
    assert "*(about 540 comments, likely 480 to 600; A1, A2.1)*" in report
    exact = render("Fee rule", [], [], [("", [Section("Fees", [Statement("x.", [("X::arg::2", None)])])])], arguments, weights=weights)
    assert "*(500 comments; A1)*" in exact                                   # a form letter is a count, not an estimate
    appendix = render_appendix("Fee rule", arguments, lambda a: None)
    assert "*oppose; a few dozen comments: individual*" in appendix and "**A2.1 Point 3.0** (a few dozen)" in appendix


def test_long_typed_comments_can_be_sampled_too():
    docket = make()
    docket.comments += [comment(100 + i, f"Long comment {i} with its own reasons about the fee. " * 70) for i in range(6)]
    plan = sampling.make_plan(docket, sample_size=5, force=True, long_sample=2)
    assert plan.parts["long typed"] == [7, 2]
    long_read = [i for i in plan.read if i.startswith("X-01") or i == "X-0007"]
    assert len(long_read) == 2 and all(plan.weights.weight[i] == 3.5 and i in plan.weights.estimated for i in long_read)
    assert "a random 2 of 7 long typed comments" in plan.describe()
    assert sampling.make_plan(docket, sample_size=5, force=True).parts["long typed"] == [7, 7]


def test_draws_are_shared_out_over_groups_in_proportion():
    assert sampling.allocate([50, 30, 20], 10) == [5, 3, 2]
    assert sampling.allocate([90, 5, 5], 6) == [4, 1, 1]       # every group gets one when there are enough draws
    assert sampling.allocate([90, 5, 5], 2) == [2, 0, 0]       # not enough for all: by size
    assert sum(sampling.allocate([7, 13, 1, 40], 17)) == 17 and sampling.allocate([3, 2], 10) == [3, 2]
    ids = [f"c{i:02d}" for i in range(30)]
    labels = [0] * 20 + [1] * 8 + [2] * 2                      # in the sorted order of ids
    drawn = sampling.draw(ids, 6, "s", labels)
    by_group = [sum(1 for i in drawn if int(i[1:]) < 20), sum(1 for i in drawn if 20 <= int(i[1:]) < 28), sum(1 for i in drawn if int(i[1:]) >= 28)]
    assert by_group == [4, 1, 1] and sum(drawn.values()) == 30   # weights add up to the whole pool
    assert sampling.draw(ids, 6, "s", labels) == drawn and len(sampling.draw(ids, 6, "s")) == 6


def test_a_stratified_plan_spreads_its_sample_over_kinds_of_comment(tmp_path):
    from pca.embed import Embedder, kmeans
    import numpy as np

    def encode(texts):  # a stand-in model: one direction per kind of comment
        return [[1.0, 0.0] if "fee" in t else [0.0, 1.0] for t in texts]

    vectors = Embedder(db=tmp_path / "e.db", encode=encode).embed(["the fee", "a visa", "the fee again"])
    assert np.allclose(vectors, [[1, 0], [0, 1], [1, 0]]) and kmeans(vectors, 2, "x")[0] == kmeans(vectors, 2, "x")[2]
    docket = make()  # 20 short comments, all about the fee
    docket.comments += [comment(200 + i, f"Comment {i} is about visa processing delays at consulates abroad.") for i in range(4)]
    embedder = Embedder(db=tmp_path / "e.db", encode=encode)
    plan = sampling.make_plan(docket, sample_size=6, force=True, strata=2, embedder=embedder)
    visa = [i for i in plan.read if i.startswith("X-02")]
    assert plan.strata == 2 and len(visa) >= 1 and "spread over 2 groups" in plan.describe()
    assert abs(sum(plan.weights.weight[i] for i in plan.weights.estimated) - 24) < 1e-9
    assert sampling.make_plan(docket, sample_size=6, force=True).strata == 0


def test_embedding_models_have_prompts_and_separate_caches(tmp_path):
    from pca.embed import Embedder, spec

    assert spec("gemma").prompt.startswith("task: clustering")
    assert spec("harrier").prompt.startswith("Instruct:")
    assert spec("some/other-model").prompt == ""
    assert Embedder("minilm").model == "sentence-transformers/all-MiniLM-L6-v2"  # old cache keys still match
    calls = []

    def encode(texts):
        calls.append(len(texts))
        return [[1.0, 0.0] for _ in texts]

    Embedder("minilm", db=tmp_path / "e.db", encode=encode).embed(["a fee"])
    Embedder("gemma", db=tmp_path / "e.db", encode=encode).embed(["a fee"])
    Embedder("gemma", db=tmp_path / "e.db", encode=encode).embed(["a fee"])
    assert calls == [1, 1]  # each model embeds the text once; the second gemma call is served from the cache


def test_estimates_get_a_range_or_only_their_size_when_few_sampled_comments_stand_behind_them():
    from pca.steps.sampling import Weights, amount, count

    sampled = {f"s{i}": 16.0 for i in range(40)}           # a sample of 40 short comments, each standing for 16
    weights = Weights(dict(sampled), set(sampled))
    many, few = [f"s{i}" for i in range(30)], ["s0", "s1", "s2"]
    assert round(weights.spread(many), 1) == round((30 * 16 * 15) ** 0.5, 1)
    assert weights.spread(["read in full"]) == 0
    # 30 sampled comments: 480, give or take about 29% (1.645 x 16 x sqrt(30 x 15/16))
    assert count(weights.of(many), True, spread=weights.spread(many)) == "about 480 comments, likely 340 to 620"
    # 3 sampled comments: 48 could be anything from a handful to about a hundred
    assert count(weights.of(few), True, spread=weights.spread(few)) == "a few dozen comments"
    assert amount(weights.of(few), True, weights.spread(few)) == "a few dozen"
    assert count(48, True) == "about 48 comments"                   # without a spread, as shown to a model
    assert count(3, False) == "3 comments" and amount(3, False) == "3"
