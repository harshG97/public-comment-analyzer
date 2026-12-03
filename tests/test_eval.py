import asyncio

from pca.baselines import build_request as single_request
from pca.baselines import collect as single_collect
from pca.evaluation.judge import Match, collect, prepare, recall, requests_of, shortlist, tokens
from pca.llm import LLM, Result
from pca.schemas import Claim, ReferenceClaim
from pca.store import Store
from tests.fakes import FakeAsyncClient, message
from tests.test_reader import make_docket


def claim(n, text):
    return Claim(claim_id=f"c{n}", comment_id="x", docket_id="X-1", text=text, stance="modify", sentence_ids=[1])


CLAIMS = [
    claim(1, "The reporting exemption for small firms should be kept."),
    claim(2, "The compliance deadline should be extended from 30 to 90 days."),
    claim(3, "Small manufacturers cannot obtain replacement parts within the 30 day deadline."),
    claim(4, "The agency should publish its cost analysis."),
]
REFERENCE = ReferenceClaim(claim_id="r1", docket_id="X-1", source="agency", origin="public",
                           summary="The compliance time should be extended to 90 days.",
                           text="United Airlines asked that the compliance time be extended from 30 to 90 days.")


def test_tokens_drop_filler_words():
    assert tokens("The commenter asked that the 90-day deadline be extended.") == ["90-day", "deadline", "extended"]


def test_shortlist_ranks_the_matching_claim_first():
    ranked = shortlist(REFERENCE, CLAIMS, k=2)
    assert ranked[0].claim_id == "c2" and len(ranked) == 2
    assert shortlist(REFERENCE, []) == []
    unrelated = [claim(9, "Wildlife habitat is affected.")]
    assert shortlist(REFERENCE, unrelated) == []


def test_judge_round_trip_and_recall(tmp_path):
    other = ReferenceClaim(claim_id="r2", docket_id="X-1", source="agency", origin="public",
                           summary="Wolves should be delisted.", text="One commenter asked to delist wolves.")
    prepared = prepare([REFERENCE, other], {"readers": CLAIMS})
    assert prepared["r2"] == []  # nothing shares a word, so no call is made

    def responder(params):
        text = params["messages"][0]["content"][-1]["text"]
        assert "REFERENCE POINT\nThe compliance time should be extended to 90 days." in text
        return message({"same": [1, 1, 99], "related": [2, 1]})

    llm = LLM(Store(tmp_path / "pca.db"), bucket="development", async_client=FakeAsyncClient(responder),
              log=lambda line: None)
    matches = collect(prepared, asyncio.run(llm.call_many(requests_of(prepared))))
    first = next(m for m in matches if m.reference_id == "r1")
    assert first.same == ["c2"] and first.related == [first.candidates[1]]
    assert recall(matches, {"c2"}) == 0.5 and recall(matches, {"c1"}) == 0.0
    assert recall([Match("r", judged=False)], {"c2"}) is None


def test_size_groups():
    from pca.evaluation.sizes import group_of, label
    assert [group_of(n) for n in (5, 8, 40, 41, 99, 100, 5000)] == [None, "small", "small", "medium", "medium", "large", "large"]
    assert label("small") == "small (8-40)" and label("large") == "large (100+)"


def test_failed_judgments_are_left_out_of_recall():
    prepared = prepare([REFERENCE], {"readers": CLAIMS})
    matches = collect(prepared, {})
    assert matches[0].judged is False and recall(matches, {"c2"}) is None


def test_single_call_baseline_validates_comment_and_sentence_numbers():
    docket = make_docket()
    request = single_request(docket)
    assert '<comment number="1">' in request.user and "See attached" not in request.user
    reply = {"claims": [
        {"comment": 1, "text": "The deadline should be 90 days.", "stance": "modify",
         "sentence_ids": [1, 2, 50], "provision_numbers": [1]},
        {"comment": 7, "text": "No such comment.", "stance": "oppose", "sentence_ids": [1], "provision_numbers": []},
        {"comment": 1, "text": "No valid sentence.", "stance": "oppose", "sentence_ids": [50], "provision_numbers": []},
    ]}
    claims, dropped = single_collect(docket, Result("k", reply))
    assert len(claims) == 1 and dropped == 2
    assert claims[0].sentence_ids == [1, 2] and claims[0].claim_id == "X-1-0002::single_call::1"
    assert single_collect(docket, None) == ([], 0)


def test_the_full_single_call_sees_the_same_text_as_the_readers():
    from tests.test_reader import make_long_docket
    docket, comment = make_long_docket()
    capped, full = single_request(docket), single_request(docket, max_tokens_per_comment=None)
    last = comment.sentences[-1].idx
    assert f"[{last}] " in full.user and f"[{last}] " not in capped.user and capped.key != full.key
    reply = {"claims": [{"comment": 1, "text": "A point from the end of the comment.", "stance": "oppose",
                         "sentence_ids": [last], "provision_numbers": []}]}
    assert single_collect(docket, Result("k", reply)) == ([], 1)  # the capped call was never shown that sentence
    claims, dropped = single_collect(docket, Result("k", reply), "single sonnet full", None)
    assert dropped == 0 and claims[0].sentence_ids == [last]
    assert claims[0].claim_id == "X-1-0009::single_sonnet_full::1"
    assert capped.max_tokens == full.max_tokens == 48_000
    docket.comments = [comment.model_copy(update={"comment_id": f"X-1-{n:04}"}) for n in range(10, 17)]
    assert single_request(docket, max_tokens_per_comment=None).max_tokens == 120_000  # a big docket gets more room
    short = make_docket()  # with no long comment the two versions are the same call
    assert single_request(short).key == single_request(short, max_tokens_per_comment=None).key


def test_each_source_is_judged_on_its_own_so_adding_one_changes_nothing_else(tmp_path):
    crowd = [claim(100 + n, "The compliance deadline should be extended from 30 to 90 days.") for n in range(20)]
    lone = [claim(1, "Extend the compliance deadline to 90 days."), claim(2, "Publish the cost analysis.")]
    alone = prepare([REFERENCE], {"small": lone})
    together = prepare([REFERENCE], {"crowded": crowd, "small": lone})
    assert len(together["r1"]) == 2 and len(alone["r1"]) == 1
    assert alone["r1"][0][0].key == together["r1"][1][0].key  # same call, so the same cached judgment
    assert all(len(candidates) <= 6 for _, candidates in together["r1"])

    def responder(params):  # the judge accepts candidate 1 of whatever list it is shown
        return message({"same": [1], "related": []})

    llm = LLM(Store(tmp_path / "pca.db"), bucket="development", async_client=FakeAsyncClient(responder),
              log=lambda line: None)
    match = collect(together, asyncio.run(llm.call_many(requests_of(together))))[0]
    assert match.same == ["c100", "c1"] and match.judged
    assert recall([match], {"c1"}) == 1.0 and recall([match], {"c2"}) == 0.0
    # a merged configuration is scored from its sources' judgments
    assert recall([match], {"c1", "c105"}) == 1.0


def test_a_point_with_a_missing_judgment_is_left_out_for_everyone():
    lone = [claim(1, "Extend the compliance deadline to 90 days.")]
    prepared = prepare([REFERENCE], {"a": lone, "b": [claim(5, "The compliance deadline of 30 days is too short.")]})
    (first, _), _ = prepared["r1"]
    from pca.llm import Result as R
    match = collect(prepared, {first.key: R(first.key, {"same": [1], "related": []})})[0]
    assert match.judged is False and recall([match], {"c1"}) is None
