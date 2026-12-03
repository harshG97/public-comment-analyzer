import gzip
import json
from pathlib import Path

import pytest

from pca.data.docket_labels import (
    attach_labels,
    commenter_group,
    load_comment_features,
    load_provisions,
    load_reference_claims,
    read_features,
    save_features,
)
from pca.data.mirrulations import MirrulationsStore

DOCKET = "ABC-2020-0001"


def _write(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _comment_json(comment_id, text, attachments=0, organization=None):
    included = [
        {"id": f"a{n}", "type": "attachments", "attributes": {"docOrder": n, "title": f"Letter {n}"}}
        for n in range(1, attachments + 1)
    ]
    return json.dumps({
        "data": {"id": comment_id, "type": "comments", "attributes": {
            "comment": text, "title": f"Comment {comment_id}", "organization": organization,
            "documentType": "Public Submission", "commentOnDocumentId": f"{DOCKET}-0001"}},
        "included": included,
    })


@pytest.fixture
def store(tmp_path):
    text = tmp_path / f"raw-data/ABC/{DOCKET}/text-{DOCKET}"
    derived = tmp_path / f"derived-data/ABC/{DOCKET}/mirrulations/extracted_txt/comments_extracted_text"
    _write(text / "docket" / f"{DOCKET}.json", json.dumps({"data": {"attributes": {"title": "Widget safety"}}}))
    _write(text / "comments" / f"{DOCKET}-0002.json",
           _comment_json(f"{DOCKET}-0002", "The 30 day deadline is too short.<br/>Small firms need 90 days &amp; guidance."))
    _write(text / "comments" / f"{DOCKET}-0010.json",
           _comment_json(f"{DOCKET}-0010", "See attached file(s)", attachments=2, organization="Widget Makers Assoc."))
    _write(text / "comments" / f"{DOCKET}-0003.json", _comment_json(f"{DOCKET}-0003", "", attachments=1))
    _write(derived / "pdfminer" / f"{DOCKET}-0010_attachment_1_extracted.txt",
           "We oppose section 5 because \nit raises costs. " + "Further detail follows here. " * 400)
    _write(derived / "pdfminer" / f"{DOCKET}-0010_attachment_2_extracted.txt", "Second letter. It adds data.")
    _write(text / "documents" / f"{DOCKET}-0001.json",
           json.dumps({"data": {"attributes": {"documentType": "Proposed Rule", "title": "NPRM"}}}))
    _write(text / "documents" / f"{DOCKET}-0001_content.htm",
           "<html><body><pre>    Makers must test widgets. \nMakers must report results.</pre></body></html>")
    _write(text / "documents" / f"{DOCKET}-0020.json",
           json.dumps({"data": {"attributes": {"documentType": "Rule", "subtype": "Final Rule", "title": "Final"}}}))
    _write(text / "documents" / f"{DOCKET}-0020_content.html",  # newer dockets in the mirror use .html
           "<html><body><pre>Comments\n\n    One commenter asked for 90 days. We agree.</pre></body></html>")
    _write(text / "documents" / f"{DOCKET}-0005.json",
           json.dumps({"data": {"attributes": {"documentType": "Supporting & Related Material"}}}))
    return MirrulationsStore(tmp_path)


def test_load_docket_builds_comments_in_natural_order(store):
    docket = store.load_docket(DOCKET, max_tokens_per_comment=8000)
    assert docket.title == "Widget safety" and docket.agency == "ABC"
    assert [c.comment_id for c in docket.comments] == [f"{DOCKET}-0002", f"{DOCKET}-0010"]
    assert docket.unreadable_comments == [f"{DOCKET}-0003"]
    typed = docket.comments[0]
    assert typed.text == "The 30 day deadline is too short. Small firms need 90 days & guidance."
    assert not typed.truncated and len(typed.sentences) == 2
    assert typed.quote([2, 1]) == typed.text


def test_attachments_are_joined_and_spans_stay_valid(store):
    comment = store.load_docket(DOCKET, max_tokens_per_comment=None).comment(f"{DOCKET}-0010")
    assert [s.kind for s in comment.segments] == ["typed", "attachment", "attachment"]
    assert comment.organization == "Widget Makers Assoc."
    assert "We oppose section 5 because it raises costs." in comment.text
    assert comment.text.endswith("Second letter. It adds data.")
    assert "".join(comment.text[s.start:s.end] for s in comment.sentences) == comment.text
    assert [a.status for a in comment.attachments] == ["extracted", "extracted"]


def test_token_cap_truncates_at_a_sentence_boundary(store):
    comment = store.load_docket(DOCKET, max_tokens_per_comment=200).comment(f"{DOCKET}-0010")
    assert comment.truncated
    assert len(comment.text) <= 200 * 4
    assert comment.text == "".join(comment.text[s.start:s.end] for s in comment.sentences)
    assert comment.full_chars > len(comment.text)
    assert all(segment.end <= len(comment.text) for segment in comment.segments)
    assert [a.name for a in comment.attachments] == ["attachment_1", "attachment_2"]


def test_a_long_comment_has_its_own_letter_read_before_exhibits(tmp_path):
    from pca.data.mirrulations import attachment_rank
    assert [attachment_rank(t) for t in ("Ex. 1 - Old comments", "Exhibit B", "Appendix C", "Final Comments",
                                         "Cover Letter", "Executive summary", None)] == [2, 2, 2, 0, 0, 1, 1]
    text = tmp_path / f"raw-data/ABC/{DOCKET}/text-{DOCKET}"
    derived = tmp_path / f"derived-data/ABC/{DOCKET}/mirrulations/extracted_txt/comments_extracted_text/pdfminer"
    _write(text / "docket" / f"{DOCKET}.json", json.dumps({"data": {"attributes": {"title": "Widget safety"}}}))
    titles = {1: "Ex. 1 - Background report", 2: "Data tables", 3: "Widget Makers Comments FINAL"}
    record = json.loads(_comment_json(f"{DOCKET}-0010", "See attached", attachments=3))
    for item in record["included"]:
        item["attributes"]["title"] = titles[item["attributes"]["docOrder"]]
    _write(text / "comments" / f"{DOCKET}-0010.json", json.dumps(record))
    _write(derived / f"{DOCKET}-0010_attachment_1_extracted.txt", "Background report text here. " * 2000)
    _write(derived / f"{DOCKET}-0010_attachment_2_extracted.txt", "Table row with numbers 1 2 3. " * 100)
    _write(derived / f"{DOCKET}-0010_attachment_3_extracted.txt", "We oppose section 5 of the rule. " * 100)
    comment = MirrulationsStore(tmp_path).load_docket(DOCKET, max_tokens_per_comment=2000, load_rules=False).comments[0]
    assert [s.name for s in comment.segments] == ["comment", "attachment_3", "attachment_2", "attachment_1"]
    assert "We oppose section 5 of the rule." in comment.text and comment.truncated
    assert [a.name for a in comment.attachments] == ["attachment_1", "attachment_2", "attachment_3"]  # listed in filing order


def test_rules_are_split_into_proposed_and_final(store):
    docket = store.load_docket(DOCKET)
    assert [r.document_id for r in docket.proposed_rules] == [f"{DOCKET}-0001"]
    assert [r.document_id for r in docket.final_rules] == [f"{DOCKET}-0020"]
    assert docket.proposed_rules[0].text == "Makers must test widgets. Makers must report results."
    assert [s.text for s in docket.final_rules[0].sentences] == ["Comments One commenter asked for 90 days. We agree."]


def test_missing_docket_raises(store):
    with pytest.raises(FileNotFoundError):
        store.load_docket("ABC-1999-0009")


def test_commenter_groups():
    assert commenter_group("trade_association") == "industry"
    assert commenter_group("tribal government") == "government"
    assert commenter_group("labor_union") == "labor"
    assert commenter_group("unknown") == "other" and commenter_group(None) == "other"


def test_feature_join_and_cache(store, tmp_path):
    features_file = tmp_path / "features.csv.gz"
    with gzip.open(features_file, "wt", newline="") as handle:
        handle.write("Document ID,Docket ID,cluster_uid,org_type,is_form_letter\n")
        handle.write(f"{DOCKET}-0002,{DOCKET},{DOCKET}::0,individual,False\n")
        handle.write(f"{DOCKET}-0010,{DOCKET},{DOCKET}::1,trade_association,True\n")
        handle.write("ZZZ-1-0001,ZZZ-1,ZZZ-1::0,individual,False\n")
    features = load_comment_features(features_file, [DOCKET])
    assert set(features) == {f"{DOCKET}-0002", f"{DOCKET}-0010"}
    save_features(features, tmp_path / "cache/features.jsonl")
    assert read_features(tmp_path / "cache/features.jsonl") == features
    docket = store.load_docket(DOCKET)
    assert attach_labels(docket, features) == 2
    assert docket.comment(f"{DOCKET}-0010").commenter_group == "industry"
    assert docket.comment(f"{DOCKET}-0010").is_form_letter is True
    assert docket.comment(f"{DOCKET}-0002").cluster_uid == f"{DOCKET}::0"


def test_provisions_and_reference_claims(tmp_path):
    provisions_file = tmp_path / "provisions.jsonl"
    provisions_file.write_text(json.dumps({
        "doc_id": f"{DOCKET}-0001", "docket_id": DOCKET, "units": [
            {"id": 1, "section": "§ 5(a)", "obligation_text": "Makers must test widgets.",
             "action_summary": "Test widgets", "type": "obligation"},
            {"id": 2, "section": "§ 5(b)", "obligation_text": "Makers must report results.", "type": "obligation"},
        ]}) + "\n")
    provisions = load_provisions(provisions_file, [DOCKET])[DOCKET]
    assert [p.provision_id for p in provisions] == [f"{DOCKET}::{DOCKET}-0001::1", f"{DOCKET}::{DOCKET}-0001::2"]
    assert provisions[0].summary == "Test widgets" and provisions[1].number == 2

    claims_file = tmp_path / "claims.jsonl.gz"
    rows = [
        {"docket_id": DOCKET, "claim_id": f"{DOCKET}::1__0", "cluster_uid": f"{DOCKET}::1",
         "unit_id": f"{DOCKET}::{DOCKET}-0001::1", "claim_text": "Testing costs too much.", "llm_label": 1},
        {"docket_id": DOCKET, "claim_id": f"{DOCKET}::1__0", "cluster_uid": f"{DOCKET}::1",
         "unit_id": f"{DOCKET}::{DOCKET}-0001::2", "claim_text": "Testing costs too much.", "llm_label": 1},
        {"docket_id": DOCKET, "claim_id": f"{DOCKET}::1__1", "cluster_uid": f"{DOCKET}::1",
         "unit_id": f"{DOCKET}::{DOCKET}-0001::2", "claim_text": "Rejected match.", "llm_label": 0},
    ]
    with gzip.open(claims_file, "wt") as handle:
        handle.write("\n".join(json.dumps(r) for r in rows) + "\n")
    claims = load_reference_claims(claims_file, [DOCKET])[DOCKET]
    assert len(claims) == 1 and claims[0].source == "docket"
    assert claims[0].provision_ids == [f"{DOCKET}::{DOCKET}-0001::1", f"{DOCKET}::{DOCKET}-0001::2"]


REAL = Path("data/mirrulations")


@pytest.mark.skipif(not (REAL / "raw-data/FAA/FAA-2017-1024").exists(), reason="real data not downloaded")
def test_real_docket_loads():
    docket = MirrulationsStore(REAL).load_docket("FAA-2017-1024")
    assert len(docket.comments) >= 15
    assert docket.final_rules and len(docket.final_rules[0].sentences) > 100
    for comment in docket.comments:
        assert "".join(comment.text[s.start:s.end] for s in comment.sentences) == comment.text
        assert len(comment.text) <= 8000 * 4


def test_readers_fill_the_kind_of_commenter_only_where_docket_has_none(tmp_path):
    import json as _json

    from pca.data.assemble import fill_commenter_groups
    from pca.schemas import Comment, Docket

    docket = Docket(docket_id="X-1", agency="X", comments=[
        Comment(comment_id="c1", docket_id="X-1", text="a", commenter_group="industry"),
        Comment(comment_id="c2", docket_id="X-1", text="b"),
        Comment(comment_id="c3", docket_id="X-1", text="c")])
    assert fill_commenter_groups(docket, tmp_path / "missing.json") == 0
    path = tmp_path / "commenters.json"
    path.write_text(_json.dumps({"c1": "individual", "c2": "advocacy"}))
    assert fill_commenter_groups(docket, path) == 1
    assert [c.commenter_group for c in docket.comments] == ["industry", "advocacy", None]  # DOCKET's label wins
