"""Labels from the DOCKET release: provisions, reference claims, commenter types.

DOCKET supplies labels only. All text comes from Mirrulations, and the two join
on the Regulations.gov document ID.
"""
from __future__ import annotations

import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from pca.schemas import CommenterGroup, Docket, Provision, ReferenceClaim

csv.field_size_limit(sys.maxsize)

_GROUPS: dict[str, CommenterGroup] = {
    "individual": "individual",
    "corporation": "industry",
    "trade_association": "industry",
    "small_business": "industry",
    "chamber_of_commerce": "industry",
    "tribal_corporation": "industry",
    "consultant": "industry",
    "ngo_advocacy": "advocacy",
    "nonprofit": "advocacy",
    "nonprofit_advocacy": "advocacy",
    "professional_society": "expert",
    "academic": "expert",
    "government": "government",
    "local_government": "government",
    "tribal_government": "government",
    "tribal_government_entity": "government",
    "municipal_corporation": "government",
    "municipal_utility": "government",
    "international_organization": "government",
    "law_firm": "law_firm",
    "labor_union": "labor",
}


def commenter_group(raw: str | None) -> CommenterGroup:
    """Map DOCKET's org_type values onto the groups used in our reports."""
    key = (raw or "").strip().lower().replace(" ", "_")
    return _GROUPS.get(key, "other")


def _open_text(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="")
    return open(path, "r", encoding="utf-8", errors="replace", newline="")


def load_comment_features(path: str | Path, docket_ids: Iterable[str]) -> dict[str, dict]:
    """document_id -> labels, read from feature_analysis_summary.csv.gz for the given dockets."""
    wanted, features = set(docket_ids), {}
    with _open_text(Path(path)) as handle:
        for row in csv.DictReader(handle):
            if row.get("Docket ID") not in wanted:
                continue
            raw = row.get("org_type") or ""
            features[row["Document ID"]] = {
                "docket_id": row["Docket ID"],
                "cluster_uid": row.get("cluster_uid") or None,
                "commenter_type_raw": raw or None,
                "commenter_group": commenter_group(raw),
                "is_form_letter": (row.get("is_form_letter") or "").strip().lower() == "true",
            }
    return features


def save_features(features: dict[str, dict], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for document_id, labels in sorted(features.items()):
            handle.write(json.dumps({"document_id": document_id, **labels}) + "\n")


def read_features(path: str | Path) -> dict[str, dict]:
    features = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                features[record.pop("document_id")] = record
    return features


def attach_labels(docket: Docket, features: dict[str, dict]) -> int:
    """Copy DOCKET's labels onto a docket's comments. Returns how many comments matched."""
    matched = 0
    for comment in docket.comments:
        labels = features.get(comment.comment_id)
        if labels is None:
            continue
        matched += 1
        comment.cluster_uid = labels.get("cluster_uid")
        comment.commenter_group = labels.get("commenter_group")
        comment.commenter_type_raw = labels.get("commenter_type_raw")
        comment.is_form_letter = labels.get("is_form_letter")
    return matched


def load_provisions(path: str | Path, docket_ids: Iterable[str] | None = None) -> dict[str, list[Provision]]:
    """docket_id -> provisions, from benchmark/proposed_rule_provisions_558.jsonl."""
    wanted = set(docket_ids) if docket_ids is not None else None
    provisions: dict[str, list[Provision]] = defaultdict(list)
    with _open_text(Path(path)) as handle:
        for line in handle:
            if not line.strip():
                continue
            record = json.loads(line)
            docket_id = record.get("docket_id")
            if wanted is not None and docket_id not in wanted:
                continue
            for unit in record.get("units") or []:
                provisions[docket_id].append(Provision(
                    provision_id=f"{docket_id}::{record.get('doc_id')}::{unit.get('id')}",
                    number=len(provisions[docket_id]) + 1,
                    section=unit.get("section") or "",
                    kind=unit.get("type") or unit.get("unit_type") or "",
                    summary=unit.get("action_summary") or unit.get("unit_summary") or "",
                    text=unit.get("obligation_text") or "",
                ))
    return dict(provisions)


def load_reference_claims(path: str | Path,
                          docket_ids: Iterable[str] | None = None) -> dict[str, list[ReferenceClaim]]:
    """docket_id -> DOCKET's extracted claims, from real_claims_matched_to_provisions_558.jsonl.gz.

    The file has one row per (claim, provision) match. Rows are grouped by claim.
    """
    wanted = set(docket_ids) if docket_ids is not None else None
    claims: dict[str, dict[str, ReferenceClaim]] = defaultdict(dict)
    with _open_text(Path(path)) as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            docket_id = row.get("docket_id")
            if wanted is not None and docket_id not in wanted:
                continue
            if row.get("llm_label") not in (1, "1", True, None):
                continue
            claim = claims[docket_id].get(row["claim_id"])
            if claim is None:
                claim = claims[docket_id][row["claim_id"]] = ReferenceClaim(
                    claim_id=row["claim_id"],
                    docket_id=docket_id,
                    source="docket",
                    text=row.get("claim_text") or "",
                    cluster_uid=row.get("cluster_uid"),
                )
            unit_id = row.get("unit_id")
            if unit_id and unit_id not in claim.provision_ids:
                claim.provision_ids.append(unit_id)
    return {docket_id: list(by_id.values()) for docket_id, by_id in claims.items()}
