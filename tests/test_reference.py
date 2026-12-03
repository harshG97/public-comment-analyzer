import asyncio

from pca.evaluation.reference import (
    assemble,
    build_requests,
    chunk_sentences,
    eligible_rules,
    merge_items,
    parse_items,
    scored,
)
from pca.llm import LLM
from pca.schemas import Docket, RuleDocument
from pca.store import Store
from pca.text import split_sentences
from tests.fakes import FakeAsyncClient, message

RULE_TEXT = (
    "Comments\n\n"
    "The agency received twelve comments on the proposed rule.\n\n"
    "Request To Extend the Compliance Time\n\n"
    "United Airlines asked that the compliance time be extended from 30 to 90 days. "
    "The carrier stated that parts are not available in time.\n\n"
    "We agree and have changed the compliance time to 90 days.\n\n"
    "Request To Withdraw the Rule\n\n"
    "One commenter asked that the rule be withdrawn because the risk analysis is incomplete.\n\n"
    "We disagree because the unsafe condition is well documented.\n\n"
    "Two peer reviewers suggested citing additional literature on valve failures.\n\n"
    "We added the citations to the preamble.\n\n"
) + "Further regulatory text follows in this part of the document. " * 90


def make_docket():
    rule = RuleDocument(document_id="X-1-0009", docket_id="X-1", doc_type="Rule", title="Final rule",
                        text=RULE_TEXT, sentences=split_sentences(RULE_TEXT))
    short = RuleDocument(document_id="X-1-0010", docket_id="X-1", doc_type="Rule", title="Correction",
                         text="A short correction.", sentences=split_sentences("A short correction."))
    return Docket(docket_id="X-1", agency="X", final_rules=[rule, short])


def ids_containing(rule, phrase):
    return [s.idx for s in rule.sentences if phrase in s.text]


def test_only_substantial_rules_are_used():
    docket = make_docket()
    assert [r.document_id for r in eligible_rules(docket)] == ["X-1-0009"]


def test_chunks_cover_every_sentence_and_overlap():
    sentences = split_sentences("This is one sentence of ordinary length for chunking. " * 300)
    chunks = chunk_sentences(sentences, max_chars=3000, overlap=4)
    assert len(chunks) > 3
    assert {s.idx for chunk in chunks for s in chunk} == {s.idx for s in sentences}
    for left, right in zip(chunks, chunks[1:]):
        assert [s.idx for s in left[-4:]] == [s.idx for s in right[:4]]
    assert all(sum(len(s.text) for s in chunk) <= 3000 for chunk in chunks)


def test_parse_items_drops_sentence_numbers_that_were_not_shown():
    data = {"items": [
        {"points": ["Extend the deadline.", " "], "comment_sentence_ids": [5, 6, 99], "response_sentence_ids": [7, 6]},
        {"points": ["Invented."], "comment_sentence_ids": [400], "response_sentence_ids": []},
        {"points": [" "], "comment_sentence_ids": [5], "response_sentence_ids": []},
    ]}
    items = parse_items(data, first=1, last=50)
    assert len(items) == 1
    assert items[0]["comment_sentence_ids"] == [5, 6] and items[0]["response_sentence_ids"] == [7]
    assert items[0]["points"] == ["Extend the deadline."]


def test_merge_items_removes_repeats_from_overlapping_chunks():
    items = [
        {"points": ["a"], "comment_sentence_ids": [10, 11], "response_sentence_ids": []},
        {"points": ["a1", "a2"], "comment_sentence_ids": [11], "response_sentence_ids": [12]},
        {"points": ["b"], "comment_sentence_ids": [20], "response_sentence_ids": [21]},
    ]
    merged = merge_items(items)
    assert [m["points"] for m in merged] == [["a1", "a2"], ["b"]]
    assert merged[0]["response_sentence_ids"] == [12] and merged[0]["comment_sentence_ids"] == [10, 11]


def test_end_to_end_reference_keeps_the_agencys_wording(tmp_path):
    docket = make_docket()
    rule = docket.final_rules[0]
    extend = ids_containing(rule, "United Airlines asked") + ids_containing(rule, "parts are not available")
    withdraw = ids_containing(rule, "rule be withdrawn")
    peer = ids_containing(rule, "peer reviewers")

    def responder(params):
        excerpt = params["messages"][0]["content"][-1]["text"]
        if "United Airlines asked" not in excerpt:
            return message({"items": []})
        return message({"items": [
            {"points": ["The compliance time should be 90 days.", "Parts are not available in time."],
             "commenters": "United Airlines", "origin": "public",
             "comment_sentence_ids": extend, "response_sentence_ids": ids_containing(rule, "We agree"),
             "disposition": "accepted"},
            {"points": ["The rule should be withdrawn."], "commenters": "one commenter", "origin": "public",
             "comment_sentence_ids": withdraw, "response_sentence_ids": ids_containing(rule, "We disagree"),
             "disposition": "rejected"},
            {"points": ["Cite more literature."], "commenters": "two peer reviewers", "origin": "peer_review",
             "comment_sentence_ids": peer, "response_sentence_ids": [], "disposition": "accepted"},
        ]})

    client = FakeAsyncClient(responder)
    llm = LLM(Store(tmp_path / "pca.db"), bucket="development", async_client=client, log=lambda line: None)
    prepared = build_requests(docket)
    assert len(prepared) >= 1 and "[1] " in prepared[0].request.user
    results = asyncio.run(llm.call_many([p.request for p in prepared]))
    claims, failed = assemble(docket, prepared, results)

    assert failed == 0 and len(claims) == 4
    first, second = claims[0], claims[1]
    assert first.claim_id == "X-1::A::X-1-0009::1.1" and second.claim_id == "X-1::A::X-1-0009::1.2"
    assert first.sentence_ids == second.sentence_ids and first.text == second.text  # one passage, two points
    assert first.source == "agency"
    assert first.text.startswith("United Airlines asked that the compliance time be extended")
    assert first.text in " ".join(s.text for s in rule.sentences)  # verbatim agency text
    assert first.disposition == "accepted" and first.commenters == "United Airlines"
    assert [c.summary for c in scored(claims)] == [
        "The compliance time should be 90 days.", "Parts are not available in time.",
        "The rule should be withdrawn."]
