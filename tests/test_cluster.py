from pca.evaluation.grouping import pair_agreement
from pca.evaluation.judge import Match
from pca.llm import HAIKU, SONNET, Result
from pca.schemas import Claim
from pca.steps.cluster import (ASSIGN_CHUNK, Group, Merged, across_request, assign_requests, build_arguments, build_points,
                               collect_assignments, combine_across, induce_request, merge_request, parse_groups, parse_merge,
                               sample, split_by_topic, topics_wanted)


def claim(n, text="The deadline is too short.", comment=None, stance="oppose", provisions=()):
    comment = comment or f"X-1-{n:04}"
    return Claim(claim_id=f"{comment}::r::{n:04}", comment_id=comment, docket_id="X-1", text=text, stance=stance,
                 sentence_ids=[1], provision_ids=list(provisions), reader_model=SONNET, found_by=[SONNET])


def test_a_large_pile_is_sampled_evenly_and_deterministically():
    claims = [claim(n) for n in range(1, 1001)]
    shown = sample(claims, 100)
    assert len(shown) == 100 and shown[0].claim_id.endswith("0001") and shown[-1].claim_id.endswith("0991")
    assert sample(list(reversed(claims)), 100) == shown and sample(claims[:5], 100) == claims[:5]


def test_listing_requests_and_what_comes_back():
    claims = [claim(1, "Extend  the deadline to 90 days."), claim(2, "Keep the exemption.")]
    request = induce_request(claims, "points", "Widget safety (X)")
    assert request.model == SONNET and request.model_defaults and request.purpose == "cluster_points"
    assert request.user == "RULE: Widget safety (X)\n\nCLAIMS\n[1] Extend the deadline to 90 days.\n[2] Keep the exemption."
    topics = induce_request(claims, "topics")
    assert topics.purpose == "cluster_topics" and topics.user.startswith("Return about 3 topics.\n\nCLAIMS")
    assert [topics_wanted(n) for n in (10, 450, 3434, 100000)] == [3, 3, 3, 25]  # about one per 1,000 claims, 3 to 25
    assert [topics_wanted(n, topic_size=150) for n in (450, 3434)] == [3, 23]
    reply = {"points": [{"title": "Longer deadline", "statement": "The deadline  should be 90 days."},
                        {"title": " ", "statement": "No title."}]}
    assert [(g.title, g.text) for g in parse_groups(Result("k", reply), "points")] == [
        ("Longer deadline", "The deadline should be 90 days.")]
    listed = parse_groups(Result("k", {"topics": [{"title": "Deadline", "description": "Timing of compliance."}]}), "topics")
    assert listed[0].text == "Timing of compliance." and parse_groups(None, "topics") == []


def test_assignment_is_chunked_shares_the_group_list_and_tolerates_bad_answers():
    claims = [claim(n) for n in range(1, ASSIGN_CHUNK + 6)]
    groups = [Group("Deadline", "The deadline is too short."), Group("Exemption", "Keep the exemption.")]
    prepared = assign_requests(claims, groups, "points", "Widget safety (X)")
    assert [len(chunk) for _, chunk in prepared] == [ASSIGN_CHUNK, 5] and prepared[0][0].model == HAIKU
    assert prepared[0][0].context == prepared[1][0].context
    assert prepared[0][0].context.startswith("RULE: Widget safety (X)\n\nPOINTS\n[1] Deadline: The deadline is too short.")
    assert prepared[1][0].user.startswith("CLAIMS\n[1] ") and assign_requests(claims, [], "points") == []
    first, second = prepared[0][0], prepared[1][0]
    results = {first.key: Result(first.key, {"assignments": [{"claim": 1, "group": 2}, {"claim": 2, "group": 9},
                                                              {"claim": 1, "group": 1}, {"claim": 99, "group": 1}]}),
               second.key: Result(second.key, None, error="boom")}
    placed = collect_assignments(prepared, results, len(groups))
    assert placed[claims[0].claim_id] == 2 and placed[claims[1].claim_id] == 0  # 9 is not a group; the first answer stands
    assert placed[claims[2].claim_id] == 0 and placed[claims[-1].claim_id] == 0  # unanswered, and a failed call
    assert len(placed) == len(claims)


def test_small_topics_and_unplaced_claims_go_to_other():
    claims = [claim(n) for n in range(1, 13)]
    topics = [Group("Deadline", "x"), Group("Costs", "y")]
    placed = {c.claim_id: 1 for c in claims[:8]} | {c.claim_id: 2 for c in claims[8:10]}
    buckets = split_by_topic(claims, topics, placed)
    assert list(buckets) == ["Deadline", "Other"] and len(buckets["Deadline"]) == 8 and len(buckets["Other"]) == 4


def make_points():
    claims = [claim(1, comment="X-1-0002", provisions=["p1"]), claim(2, comment="X-1-0002", provisions=["p1"]),
              claim(3, "Parts take months to arrive.", comment="X-1-0003", stance="modify"),
              claim(4, "Keep the exemption.", comment="X-1-0003", stance="support"),
              claim(5, "Something else entirely.", comment="X-1-0004")]
    groups = [Group("Nobody", "No claim makes this."), Group("Exemption", "Keep the exemption."),
              Group("Too short", "The deadline is too short."), Group("Parts", "Parts take months to arrive.")]
    placed = {claims[0].claim_id: 3, claims[1].claim_id: 3, claims[2].claim_id: 4, claims[3].claim_id: 2}
    points, unplaced = build_points(claims, groups, placed)
    return claims, points, unplaced


def test_points_keep_their_claims_and_empty_ones_are_dropped():
    claims, points, unplaced = make_points()
    assert [p.title for p in points] == ["Exemption", "Too short", "Parts"]  # one comment each, so the listed order holds
    assert points[1].claim_ids == [claims[0].claim_id, claims[1].claim_id] and points[1].comment_ids == ["X-1-0002"]
    assert [c.claim_id for c in unplaced] == [claims[4].claim_id]


def test_the_grouping_is_repaired_so_every_point_is_in_one_argument():
    claims, points, _ = make_points()
    request = merge_request(points, "Widget safety (X)")
    assert request.purpose == "cluster_merge" and "[2] Too short: The deadline is too short. (1 comment)" in request.user
    assert merge_request(points[:1]) is None
    reply = {"arguments": [{"title": "Longer deadline", "statement": "The deadline should be longer.", "points": [2, 3, 3, 9]},
                           {"title": "Also the deadline", "statement": "Repeats a point.", "points": [3]},
                           {"title": "", "statement": "No title.", "points": [1]}]}
    merged = parse_merge(Result("k", reply), len(points))
    assert [(m.title, m.members) for m in merged] == [("Longer deadline", [2, 3]), ("", [1])]  # point 1 was left out, so it stands alone
    assert [m.members for m in parse_merge(None, 3)] == [[1], [2], [3]]  # a failed call: every point is its own argument


def test_every_claim_lands_in_exactly_one_argument():
    claims, points, unplaced = make_points()
    merged = [Merged("Longer deadline", "The deadline should be longer.", [2, 3]), Merged("", "", [1])]
    arguments = build_arguments("X-1", "Timing", 2, claims, points, unplaced, merged,
                                {"X-1-0002": "industry", "X-1-0003": "individual"})
    assert [a.argument_id for a in arguments] == ["X-1::arg::2.1", "X-1::arg::2.2", "X-1::arg::2.3"]
    main, alone_point, unclustered = arguments
    assert main.title == "Longer deadline" and main.topic == "Timing" and [p.title for p in main.points] == ["Too short", "Parts"]
    assert len(main.claim_ids) == 3 and main.comment_ids == ["X-1-0002", "X-1-0003"]
    assert main.counts_by_group == {"industry": 1, "individual": 1} and main.stance_counts == {"oppose": 2, "modify": 1}
    assert main.stance == "oppose" and main.provision_id == "p1" and not main.unclustered  # stance is the claims' majority
    assert alone_point.title == "Exemption" and alone_point.text == "Keep the exemption." and alone_point.stance == "support"
    assert unclustered.unclustered and unclustered.text == "Something else entirely." and unclustered.points == []
    assert sorted(i for a in arguments for i in a.claim_ids) == sorted(c.claim_id for c in claims)


def test_pair_agreement_counts_pairs_that_should_be_together_and_apart():
    matches = [Match("r1", same=["a", "b", "zzz"]), Match("r2", same=["c"]), Match("r3", same=["a", "d"]),
               Match("r4", same=["e"], judged=False)]
    good = pair_agreement(matches, {"a": "A1", "b": "A1", "c": "A2", "d": "A1", "e": "A9"})
    assert good == {"together": 2, "together_kept": 2, "apart": 4, "apart_kept": 3}  # (b, d) share an argument
    lumped = pair_agreement(matches, {k: "A1" for k in "abcd"})
    assert lumped["together_kept"] == 2 and lumped["apart_kept"] == 0


def test_arguments_taking_the_same_position_in_different_topics_are_joined():
    def pile(topic, slot, comments, stance="oppose"):
        claims = [claim(100 * slot + n, f"Reason {topic} {n}.", comment=c, stance=stance) for n, c in enumerate(comments)]
        groups = [Group(f"{topic} reason", f"A reason about {topic}.")]
        points, unplaced = build_points(claims, groups, {c.claim_id: 1 for c in claims[:-1]}, topic)
        return build_arguments("X-1", topic, slot, claims, points, unplaced, [Merged("Oppose the rule", "The rule should be withdrawn.", [1])])

    habitat = pile("Habitat", 1, ["k1", "k2", "k3", "k9"])       # the last claim of each pile fits no point
    disease = pile("Disease", 2, ["k2", "k4", "k8"])
    support = pile("General", 3, ["k5", "k6", "k7"], stance="support")
    arguments = sorted(habitat + disease + support, key=lambda a: a.unclustered)
    numbered = [a for a in arguments if not a.unclustered]
    assert [a.topic for a in numbered] == ["Habitat", "Disease", "General"] and numbered[0].points[0].topic == "Habitat"
    request = across_request(numbered, "Widget safety (X)")
    assert request.purpose == "cluster_merge" and "[1] Oppose the rule: The rule should be withdrawn. (3 comments)" in request.user
    merged = [Merged("Oppose the rule", "The rule should be withdrawn.", [1, 2]), Merged("", "", [3])]
    final = combine_across("X-1", arguments, merged, {"k1": "industry"})
    joined, alone = final[0], final[1]
    assert [a.argument_id for a in final[:2]] == ["X-1::arg::1", "X-1::arg::2"]
    assert joined.comment_ids == ["k1", "k2", "k3", "k4"] and joined.topic == ""       # k2 commented in both topics: counted once
    assert [p.topic for p in joined.points] == ["Habitat", "Disease"] and joined.counts_by_group == {"industry": 1, "other": 3}
    assert joined.stance == "oppose" and len(joined.claim_ids) == 5
    assert alone.topic == "General" and alone.title == "Oppose the rule" and alone.stance == "support"  # stance from its claims
    assert sum(a.unclustered for a in final) == 3 and final[-1].argument_id == "X-1::arg::5"
    assert sorted(c for a in final for c in a.claim_ids) == sorted(c for a in arguments for c in a.claim_ids)


def test_topics_and_joins_scale_with_options():
    from pca.steps import cluster
    assert cluster.topics_wanted(40_000) == 25 and cluster.topics_wanted(40_000, max_topics=100) == 40
    assert cluster.topics_wanted(40_000, max_topics=100, topic_size=150) == 100
    assert cluster.topics_wanted(200) == 3
    from pca.schemas import Argument
    arguments = [Argument(argument_id=f"X::arg::{i}", docket_id="X", provision_id="general", text="t", stance="oppose",
                          claim_ids=[f"c{i}"], unclustered=(i % 5 == 0)) for i in range(1, 13)]
    chunks = cluster.join_chunks(arguments, join_max=4)
    assert [len(c) for c in chunks] == [4, 4, 2] and all(not a.unclustered for c in chunks for a in c)
    assert len(cluster.join_chunks(arguments)) == 1
    # later steps deal the arguments out in turn, so arguments from different chunks of the step before meet
    later = cluster.join_chunks(arguments, join_max=4, step=2)
    assert [[a.argument_id[-2:].strip(":") for a in c] for c in later] == [["1", "4", "8", "12"], ["2", "6", "9"], ["3", "7", "11"]]
    request = cluster.induce_request([], "points", model_defaults=False)
    assert not request.model_defaults and cluster.induce_request([], "points").model_defaults


def test_piles_can_be_formed_by_embedding_and_named(tmp_path):
    from pca.embed import Embedder
    from pca.llm import Result
    from pca.schemas import Claim
    from pca.steps import cluster

    def claim(n, text):
        return Claim(claim_id=f"X-1-{n:04d}::m::1", comment_id=f"X-1-{n:04d}", docket_id="X-1", text=text, stance="oppose",
                     sentence_ids=[1])

    claims = [claim(i, "The fee is too high.") for i in range(5)] + [claim(10 + i, "Visa delays hurt students.") for i in range(3)]
    embedder = Embedder(db=tmp_path / "e.db", encode=lambda texts: [[1.0, 0.0] if "fee" in t else [0.0, 1.0] for t in texts])
    piles = cluster.embedding_piles(claims, 2, "s", embedder)
    assert [len(p) for p in piles] == [5, 3] and {c.text for c in piles[1]} == {"Visa delays hurt students."}
    request = cluster.name_request(piles[0], "Widget rule (X)")
    assert request.purpose == "cluster_name" and request.user.startswith("RULE: Widget rule (X)\n\nCLAIMS\n[1] The fee is too high.")
    assert cluster.parse_name(Result("k", {"title": " Fees  for students "}), "Pile 1") == "Fees for students"
    assert cluster.parse_name(None, "Pile 1") == "Pile 1"


def test_pile_settings_are_recorded_only_for_piles_by_embedding():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "run_cluster.py"
    spec = importlib.util.spec_from_file_location("run_cluster", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    plain = module.settings(module.build_parser().parse_args(["--dockets", "x.txt"]))
    assert "piles" not in plain  # arguments clustered before the option existed still match
    embedded = module.settings(module.build_parser().parse_args(["--dockets", "x.txt", "--piles", "embed", "--embed-model", "gemma"]))
    assert embedded == {**plain, "piles": "embed", "embed_model": "gemma"}


def test_a_pile_is_halved_by_taking_every_other_claim():
    from pca.schemas import Claim
    from pca.steps import cluster

    claims = [Claim(claim_id=f"X-{n:02d}", comment_id=f"c{n}", docket_id="X", text=f"t{n}", stance="oppose", sentence_ids=[1])
              for n in range(7)]
    first, second = cluster.halves(list(reversed(claims)))
    assert [c.claim_id for c in first] == ["X-00", "X-02", "X-04", "X-06"]
    assert [c.claim_id for c in second] == ["X-01", "X-03", "X-05"]
