import asyncio

from pca.llm import HAIKU, LLM, SONNET
from pca.schemas import Claim, Comment, Docket, Provision
from pca.steps.merge import merge_claims
from pca.steps.reader import PART_CHARS, build_requests, collect, comment_block, flatten, provision_listing, split_parts
from pca.store import Store
from pca.text import split_sentences
from tests.fakes import FakeAsyncClient, message

TEXT = ("The 30 day compliance window is too short for small manufacturers. "
        "We ask the agency to allow 90 days instead. "
        "We support the reporting exemption for firms with fewer than ten employees.")


def make_docket():
    comment = Comment(comment_id="X-1-0002", docket_id="X-1", text=TEXT, sentences=split_sentences(TEXT))
    short = Comment(comment_id="X-1-0003", docket_id="X-1", text="See attached", sentences=split_sentences("See attached"))
    provisions = [
        Provision(provision_id="X-1::X-1-0001::1", number=1, section="§ 5(a)", summary="Comply within 30 days."),
        Provision(provision_id="X-1::X-1-0001::2", number=2, section="§ 5(b)", summary="Small firms need not report."),
    ]
    return Docket(docket_id="X-1", agency="X", comments=[comment, short], provisions=provisions)


def claim(n, sentence_ids, stance="oppose", model=HAIKU):
    return Claim(claim_id=f"c::{model}::{n}", comment_id="c", docket_id="X-1", text=f"claim {n}", stance=stance,
                 sentence_ids=sentence_ids, reader_model=model, found_by=[model])


def test_prompt_parts():
    docket = make_docket()
    assert provision_listing(docket.provisions) == (
        "PROVISIONS\n[P1] § 5(a) Comply within 30 days.\n[P2] § 5(b) Small firms need not report.")
    block = comment_block(docket.comments[0])
    assert block.startswith("<comment>\n[1] The 30 day") and block.endswith("</comment>") and "[3] We support" in block
    assert provision_listing([]).endswith("(none available)")


def test_requests_skip_tiny_comments_and_share_the_cacheable_context():
    docket = make_docket()
    requests = build_requests(docket, HAIKU)
    assert list(requests) == ["X-1-0002"]
    assert len(requests["X-1-0002"]) == 1  # a short comment is one call
    params = requests["X-1-0002"][0].params()
    assert params["messages"][0]["content"][0]["text"].startswith("PROVISIONS")
    assert "cache_control" in params["messages"][0]["content"][0]


def test_strategies_use_different_prompts_and_fall_back_without_provisions():
    docket = make_docket()
    by_comment = build_requests(docket, SONNET)["X-1-0002"][0]
    by_provision = build_requests(docket, SONNET, "provision")["X-1-0002"][0]
    assert by_comment.system != by_provision.system and by_comment.key != by_provision.key
    assert "provisions one at a time" in by_provision.system
    assert by_comment.user == by_provision.user and by_comment.schema == by_provision.schema
    docket.provisions = []
    assert build_requests(docket, SONNET, "provision")["X-1-0002"][0].key == build_requests(docket, SONNET)["X-1-0002"][0].key


def test_a_label_keeps_two_readers_on_one_model_apart(tmp_path):
    docket = make_docket()
    reply = {"commenter_group": "industry", "claims": [
        {"text": "The 30 day compliance window is too short.", "stance": "oppose", "sentence_ids": [1], "provision_numbers": [1]}]}
    llm = LLM(Store(tmp_path / "pca.db"), bucket="development",
              async_client=FakeAsyncClient(lambda params: message(reply)), log=lambda line: None)
    first, second = build_requests(docket, SONNET), build_requests(docket, SONNET, "provision")
    results = asyncio.run(llm.call_many(flatten(first) + flatten(second)))
    a = collect(docket, SONNET, first, results).claims["X-1-0002"][0]
    b = collect(docket, SONNET, second, results, label="sonnet-provision").claims["X-1-0002"][0]
    assert a.claim_id == f"X-1-0002::{SONNET}::1" and a.found_by == [SONNET]
    assert b.claim_id == "X-1-0002::sonnet-provision::1" and b.found_by == ["sonnet-provision"]
    assert a.reader_model == b.reader_model == SONNET


def test_reader_validates_what_the_model_returns(tmp_path):
    docket = make_docket()
    reply = {"commenter_group": "industry", "claims": [
        {"text": "The 30 day compliance window should be 90 days.", "stance": "modify",
         "sentence_ids": [1, 2, 9], "provision_numbers": [1, 7]},
        {"text": "The reporting exemption for small firms is welcome.", "stance": "support",
         "sentence_ids": [3], "provision_numbers": [2]},
        {"text": "Invented claim.", "stance": "oppose", "sentence_ids": [40], "provision_numbers": []},
        {"text": "  ", "stance": "oppose", "sentence_ids": [1], "provision_numbers": []},
    ]}
    client = FakeAsyncClient(lambda params: message(reply))
    llm = LLM(Store(tmp_path / "pca.db"), bucket="development", async_client=client, log=lambda line: None)
    requests = build_requests(docket, HAIKU)
    results = asyncio.run(llm.call_many(flatten(requests)))
    output = collect(docket, HAIKU, requests, results)

    claims = output.claims["X-1-0002"]
    assert [c.sentence_ids for c in claims] == [[1, 2], [3]]
    assert claims[0].provision_ids == ["X-1::X-1-0001::1"] and claims[0].stance == "modify"
    assert claims[0].claim_id == f"X-1-0002::{HAIKU}::1" and claims[0].found_by == [HAIKU]
    assert output.dropped_claims == 2 and output.dropped_sentence_ids == 2
    assert output.skipped == ["X-1-0003"] and output.failed == [] and output.groups == {"X-1-0002": "industry"}
    comment = docket.comment("X-1-0002")
    assert comment.quote(claims[0].sentence_ids).startswith("The 30 day compliance window is too short")


def test_failed_calls_are_reported_not_hidden(tmp_path):
    docket = make_docket()
    client = FakeAsyncClient(lambda params: message(None, text="oops"))
    llm = LLM(Store(tmp_path / "pca.db"), bucket="development", async_client=client, log=lambda line: None)
    requests = build_requests(docket, HAIKU)
    output = collect(docket, HAIKU, requests, asyncio.run(llm.call_many(flatten(requests))))
    assert output.failed == ["X-1-0002"] and output.claims == {}


def make_long_docket():
    text = " ".join(f"Point number {n} is that section {n} of the rule costs small firms too much money."
                    for n in range(1, 1201))
    comment = Comment(comment_id="X-1-0009", docket_id="X-1", text=text, sentences=split_sentences(text))
    docket = make_docket()
    docket.comments = [comment]
    return docket, comment


def test_a_long_comment_is_split_into_parts_that_cover_every_sentence_once():
    docket, comment = make_long_docket()
    parts = split_parts(comment.sentences)
    assert len(parts) == 4 and 3 * PART_CHARS < len(comment.text) <= 4 * PART_CHARS
    assert [s.idx for part in parts for s in part] == [s.idx for s in comment.sentences]
    assert all(part[-1].end - part[0].start <= PART_CHARS for part in parts)
    requests = build_requests(docket, HAIKU)["X-1-0009"]
    assert len(requests) == 4 and len({r.key for r in requests}) == 4
    assert requests[1].user.startswith("This is part 2 of 4 of one long comment.")
    assert f"[{parts[1][0].idx}] " in requests[1].user and f"[{parts[0][0].idx}] Point" not in requests[1].user
    assert requests[0].context == requests[2].context  # the provisions are still shared and cacheable
    assert split_parts([]) == [] and len(split_parts(comment.sentences[:5])) == 1


def test_claims_from_parts_keep_whole_comment_sentence_numbers(tmp_path):
    docket, comment = make_long_docket()
    parts = split_parts(comment.sentences)
    starts = [part[0].idx for part in parts]

    def responder(params):
        text = params["messages"][0]["content"][-1]["text"]
        if "part 4 of 4" in text:
            return message(None, text="oops")  # the last part fails
        first = int(text.split("[", 1)[1].split("]", 1)[0])  # first sentence number shown in this part
        return message({"commenter_group": "industry", "claims": [
            {"text": f"Claim on sentence {first}.", "stance": "oppose", "sentence_ids": [first], "provision_numbers": []},
            {"text": "Cites a sentence from another part.", "stance": "oppose",
             "sentence_ids": [1 if first > 1 else starts[1]], "provision_numbers": []}]})

    llm = LLM(Store(tmp_path / "pca.db"), bucket="development", async_client=FakeAsyncClient(responder),
              log=lambda line: None)
    requests = build_requests(docket, HAIKU)
    output = collect(docket, HAIKU, requests, asyncio.run(llm.call_many(flatten(requests))))
    claims = output.claims["X-1-0009"]
    assert [c.sentence_ids for c in claims] == [[starts[0]], [starts[1]], [starts[2]]]
    assert [c.claim_id for c in claims] == [f"X-1-0009::{HAIKU}::{n}" for n in (1, 2, 3)]  # numbering runs on
    assert output.dropped_claims == 3  # a part may only cite the sentences it was shown
    assert output.partial == ["X-1-0009"] and output.failed == []
    assert comment.quote(claims[1].sentence_ids).startswith(f"Point number {starts[1]} ")


def test_merge_keeps_the_union_and_counts_differences():
    primary = [claim(1, [1, 2], "support", SONNET), claim(2, [5], "oppose", SONNET)]
    secondary = [claim(1, [2], "oppose", HAIKU), claim(2, [8, 9], "support", HAIKU)]
    result = merge_claims(primary, secondary)
    assert [c.claim_id for c in result.claims] == [
        f"c::{SONNET}::1", f"c::{SONNET}::2", f"c::{HAIKU}::1", f"c::{HAIKU}::2"]
    assert result.shared == 2 and result.only_primary == 1 and result.only_secondary == 1
    assert result.claims[0].found_by == [SONNET, HAIKU] and result.claims[2].found_by == [SONNET, HAIKU]
    assert result.stance_conflicts == [(f"c::{SONNET}::1", f"c::{HAIKU}::1")]
    assert result.disagreement == 0.75


def test_merge_never_drops_a_primary_claim_and_removes_only_exact_duplicates():
    primary = [claim(1, [1, 5], "support", SONNET), claim(2, [7], "modify", SONNET)]
    secondary = [claim(1, [1], "support", HAIKU), claim(2, [5], "modify", HAIKU), claim(3, [7], "oppose", HAIKU)]
    result = merge_claims(primary, secondary)
    kept = [c.claim_id for c in result.claims]
    assert kept == [f"c::{SONNET}::1", f"c::{SONNET}::2", f"c::{HAIKU}::1", f"c::{HAIKU}::2"]
    assert result.duplicates_removed == 1 and result.shared == 4
    assert result.only_primary == 0 and result.only_secondary == 0
    assert result.stance_conflicts == [] and result.stance_differences == 1  # modify vs oppose on sentence 7


def test_merge_handles_empty_sides():
    primary, secondary = [claim(1, [1], model=SONNET)], [claim(1, [1])]
    assert [c.reader_model for c in merge_claims(primary, secondary).claims] == [SONNET]
    assert merge_claims([], []).claims == [] and merge_claims([], []).disagreement == 0.0
    assert merge_claims([], secondary).only_secondary == 1
    assert merge_claims(primary, []).only_primary == 1
