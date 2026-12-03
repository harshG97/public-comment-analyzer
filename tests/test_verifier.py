import asyncio

from pca.llm import HAIKU, LLM, SONNET, Result
from pca.schemas import Claim, Comment, Docket
from pca.steps.verifier import GROUP, apply, build_request, build_requests, collect, groups, sentence_block, shown_sentences
from pca.store import Store
from pca.text import split_sentences
from tests.fakes import FakeAsyncClient, message

TEXT = " ".join(f"Sentence number {n} says that part {n} of the rule should change." for n in range(1, 41))


def make():
    comment = Comment(comment_id="X-1-0002", docket_id="X-1", text=TEXT, sentences=split_sentences(TEXT))
    return Docket(docket_id="X-1", agency="X", comments=[comment]), comment


def claim(n, sentence_ids, stance="modify", comment_id="X-1-0002"):
    return Claim(claim_id=f"{comment_id}::r::{n}", comment_id=comment_id, docket_id="X-1", text=f"Part {n} should change.",
                 stance=stance, sentence_ids=sentence_ids, reader_model=SONNET, found_by=[SONNET])


def test_the_verifier_sees_cited_sentences_with_neighbours_and_nothing_else():
    docket, comment = make()
    claims = [claim(1, [5]), claim(2, [20, 21])]
    assert [s.idx for s in shown_sentences(comment, claims)] == [4, 5, 6, 19, 20, 21, 22]
    block = sentence_block(shown_sentences(comment, claims))
    assert "[6] Sentence number 6" in block and "\n...\n[19] " in block and "[7] " not in block
    request = build_request(comment, claims)
    assert "[1] Part 1 should change. (cites 5)" in request.user and "(cites 20, 21)" in request.user
    assert request.context == "" and "PROVISIONS" not in request.user  # clean context: no provisions, no reader prompt
    assert not request.user.startswith("RULE:") and build_request(comment, claims, rule="Widget safety (X)").user.startswith(
        "RULE: Widget safety (X)\n\n<sentences>")
    assert "modify" not in request.user  # the reader's stance is not shown
    assert shown_sentences(comment, [claim(3, [1]), claim(4, [40])])[0].idx == 1  # no neighbours beyond the ends


def test_claims_are_grouped_by_comment_in_text_order_and_checked_once():
    docket, comment = make()
    many = [claim(n, [41 - n]) for n in range(1, 31)]
    parts = groups(many)
    assert [len(p) for p in parts] == [GROUP, 10] and parts[0][0].sentence_ids == [11]
    prepared = build_requests(docket, many + many[:5] + [claim(99, [1], comment_id="other")], HAIKU)
    assert [len(c) for _, c in prepared] == [GROUP, 10]  # duplicates collapse; a claim from an unknown comment is skipped
    assert prepared[0][0].model == HAIKU and prepared[0][0].key != prepared[1][0].key


def test_verdicts_are_matched_by_number_and_gaps_are_reported(tmp_path):
    docket, comment = make()
    claims = [claim(1, [5], "oppose"), claim(2, [20]), claim(3, [30])]
    reply = {"verdicts": [
        {"claim": 1, "label": "supported", "stance": "modify", "reason": ""},
        {"claim": 2, "label": "overstated", "stance": "unclear", "reason": " Sentence 20 is about part 20. "},
        {"claim": 2, "label": "supported", "stance": "modify", "reason": ""},   # a second verdict for the same claim is ignored
        {"claim": 9, "label": "supported", "stance": "modify", "reason": ""},   # no such claim
    ]}
    llm = LLM(Store(tmp_path / "pca.db"), bucket="development",
              async_client=FakeAsyncClient(lambda params: message(reply)), log=lambda line: None)
    prepared = build_requests(docket, claims)
    output = collect(prepared, asyncio.run(llm.call_many([r for r, _ in prepared])))
    assert {k.split("::")[-1]: v.label for k, v in output.verdicts.items()} == {"1": "supported", "2": "overstated"}
    assert output.verdicts["X-1-0002::r::2"].reason == "Sentence 20 is about part 20."
    assert output.verdicts["X-1-0002::r::1"].stance == "modify"  # the verifier's own reading, not the reader's "oppose"
    assert output.missing == ["X-1-0002::r::3"]
    assert [c.status for c in apply(claims, output.verdicts)] == ["verified", "partial", "unverified"]
    from pca.schemas import Verdict
    statuses = {label: apply(claims[:1], {claims[0].claim_id: Verdict(claim_id=claims[0].claim_id, label=label)})[0].status
                for label in ("supported", "citation", "overstated", "unsupported")}
    assert statuses == {"supported": "verified", "citation": "partial", "overstated": "partial", "unsupported": "rejected"}
    assert claims[0].status == "extracted"  # the originals are untouched


def test_a_failed_call_leaves_its_claims_unverified():
    docket, comment = make()
    prepared = build_requests(docket, [claim(1, [5]), claim(2, [6])])
    output = collect(prepared, {prepared[0][0].key: Result(prepared[0][0].key, None, error="boom")})
    assert output.verdicts == {} and len(output.missing) == 2
