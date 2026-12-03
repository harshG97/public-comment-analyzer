"""Check 2: which DOCKETBench dockets can be used for evaluation?

Downloads about 1.6 GB of the DOCKET release into data/docket/, keeps only the
558 benchmark dockets, and reports for each one:
  - how many comments and form-letter clusters it has, and whether their text is present
  - whether a final rule is present and how much response-to-comments text it has

Writes data/subset/comments.jsonl, data/subset/rules.jsonl and data/candidates.csv.
Usage, from the project root:

    python scripts/build_candidates.py > candidates_report.txt 2>&1
"""
import argparse
import csv
import gzip
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

REPO_ID = "docket-dataset-bench/docket-bench"
SMALL_FILES = [
    "benchmark/benchmark_dockets_558.jsonl",
    "feature_analysis_summary.csv.gz",
]
RAW_TEXT_FILES = [
    "raw_text/bulk_downloads_all_text.csv.gz",
    "raw_text/public_submission_all_text.csv.gz",
    "raw_text/public_submissions_all_text.csv.gz",
    "raw_text/public_submission_2_all_text.csv",
    "raw_text/public_submission_3_all_text.csv",
    "raw_text/proposed_rule_all_text.csv.gz",
    "raw_text/proposed_rule_2_all_text.csv.gz",
    "raw_text/proposed_rules_all_text.csv.gz",
    "raw_text/rule_all_text.csv.gz",
    "raw_text/rule_2_all_text.csv.gz",
    "raw_text/rule_3_all_text.csv.gz",
    "raw_text/rules_all_text.csv.gz",
]
RESPONSE_MARK = re.compile(r"\bResponse\s*:")
COMMENTER_MARK = re.compile(r"\b[Cc]ommenters?\b")

csv.field_size_limit(sys.maxsize)


def open_text(path):
    path = Path(path)
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="")
    return open(path, "r", encoding="utf-8", errors="replace", newline="")


def download(data_dir):
    from huggingface_hub import hf_hub_download

    for name in SMALL_FILES + RAW_TEXT_FILES:
        print(f"downloading {name}", flush=True)
        hf_hub_download(REPO_ID, name, repo_type="dataset", local_dir=data_dir)


def load_dockets(data_dir):
    units = {}
    with open_text(Path(data_dir) / "benchmark/benchmark_dockets_558.jsonl") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                units[record["docket_id"]] = record.get("n_units")
    return units


def scan_features(data_dir, dockets):
    """Per docket: comment count, cluster count, attachment count."""
    stats = defaultdict(lambda: {"docs": set(), "clusters": set(), "attach": 0})
    with open_text(Path(data_dir) / "feature_analysis_summary.csv.gz") as handle:
        for row in csv.DictReader(handle):
            docket = row.get("Docket ID")
            if docket not in dockets:
                continue
            entry = stats[docket]
            entry["docs"].add(row.get("Document ID"))
            entry["clusters"].add(row.get("cluster_uid"))
            if row.get("has_attachment_files") == "True":
                entry["attach"] += 1
    return stats


def scan_raw_text(data_dir, dockets, out_dir):
    """Stream every raw_text file once and keep documents from the benchmark dockets."""
    comments, rules = {}, {}
    for name in RAW_TEXT_FILES:
        path = Path(data_dir) / name
        if not path.exists():
            print(f"missing, skipped: {name}")
            continue
        print(f"scanning {name}", flush=True)
        with open_text(path) as handle:
            for row in csv.DictReader(handle):
                docket = row.get("Docket ID")
                if docket not in dockets:
                    continue
                doc_type = (row.get("Document Type") or "").strip()
                record = {
                    "document_id": row.get("Document ID"),
                    "docket_id": docket,
                    "document_type": doc_type,
                    "title": row.get("Title"),
                    "comment_on": row.get("Comment on Document ID"),
                    "organization": row.get("Organization Name"),
                    "comment": row.get("Comment") or "",
                    "attachment_files": row.get("Attachment Files") or "",
                    "canonical_text": row.get("canonical_text") or "",
                }
                if doc_type == "Public Submission":
                    target = comments
                elif doc_type in ("Rule", "Proposed Rule"):
                    target = rules
                else:
                    continue
                previous = target.get(record["document_id"])
                if previous is None or len(record["canonical_text"]) > len(previous["canonical_text"]):
                    target[record["document_id"]] = record

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for filename, records in (("comments.jsonl", comments), ("rules.jsonl", rules)):
        with open(out_dir / filename, "w", encoding="utf-8") as handle:
            for record in records.values():
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return comments, rules


def build_table(units, features, comments, rules):
    by_docket_comments = defaultdict(list)
    for record in comments.values():
        by_docket_comments[record["docket_id"]].append(record)
    by_docket_rules = defaultdict(list)
    for record in rules.values():
        by_docket_rules[record["docket_id"]].append(record)

    rows = []
    for docket, n_units in sorted(units.items()):
        feature = features.get(docket, {"docs": set(), "clusters": set(), "attach": 0})
        found = by_docket_comments.get(docket, [])
        lengths = [len(r["canonical_text"]) for r in found] or [0]
        final_text = "\n".join(
            r["canonical_text"] for r in by_docket_rules.get(docket, []) if r["document_type"] == "Rule"
        )
        rows.append({
            "docket_id": docket,
            "n_units": n_units,
            "n_comments": len(feature["docs"]),
            "n_clusters": len(feature["clusters"]),
            "n_with_attachments": feature["attach"],
            "n_comment_texts_found": len(found),
            "median_comment_chars": int(statistics.median(lengths)),
            "total_comment_chars": sum(lengths),
            "n_final_rule_docs": sum(1 for r in by_docket_rules.get(docket, []) if r["document_type"] == "Rule"),
            "n_proposed_rule_docs": sum(
                1 for r in by_docket_rules.get(docket, []) if r["document_type"] == "Proposed Rule"
            ),
            "final_rule_chars": len(final_text),
            "n_response_markers": len(RESPONSE_MARK.findall(final_text)),
            "n_commenter_mentions": len(COMMENTER_MARK.findall(final_text)),
        })
    return rows


def is_candidate(row):
    has_text = row["n_comments"] > 0 and row["n_comment_texts_found"] >= 0.9 * row["n_comments"]
    has_responses = row["n_response_markers"] >= 5 or row["n_commenter_mentions"] >= 10
    return has_text and has_responses and 5 <= row["n_clusters"] <= 100


def report(rows, comments):
    total = len(rows)
    print(f"\nbenchmark dockets: {total}")
    print(f"with any comment text found: {sum(r['n_comment_texts_found'] > 0 for r in rows)}")
    print(f"with text for at least 90% of comments: "
          f"{sum(r['n_comments'] > 0 and r['n_comment_texts_found'] >= 0.9 * r['n_comments'] for r in rows)}")
    print(f"with a final rule text over 5,000 chars: {sum(r['final_rule_chars'] > 5000 for r in rows)}")
    print(f"with 5+ 'Response:' markers: {sum(r['n_response_markers'] >= 5 for r in rows)}")
    print(f"with 10+ commenter mentions: {sum(r['n_commenter_mentions'] >= 10 for r in rows)}")

    clusters = sorted(r["n_clusters"] for r in rows)
    if clusters:
        cuts = [clusters[int(q * (len(clusters) - 1))] for q in (0.25, 0.5, 0.75, 0.9)]
        print(f"clusters per docket: p25={cuts[0]} median={cuts[1]} p75={cuts[2]} p90={cuts[3]} max={clusters[-1]}")

    picked = [r for r in rows if is_candidate(r)]
    print(f"\nCANDIDATES (text present, response section present, 5 to 100 clusters): {len(picked)}")
    print(f"  clusters in candidates: {sum(r['n_clusters'] for r in picked)}")
    print(f"  comment characters in candidates: {sum(r['total_comment_chars'] for r in picked):,} "
          f"(about {sum(r['total_comment_chars'] for r in picked) // 4:,} tokens)")

    attached = [c for c in comments.values() if c["attachment_files"].strip()]
    longer = sum(len(c["canonical_text"]) > len(c["comment"]) + 500 for c in attached)
    print(f"\ncomments with attachment files: {len(attached)}")
    print(f"  of those, canonical_text is much longer than the typed comment: {longer} "
          f"(if high, attachment text is included)")

    print("\nfirst 15 candidates:")
    for row in picked[:15]:
        print(f"  {row['docket_id']}: clusters={row['n_clusters']} final_rule_chars={row['final_rule_chars']} "
              f"response_markers={row['n_response_markers']} commenter_mentions={row['n_commenter_mentions']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="data/docket")
    parser.add_argument("--out-dir", default="data/subset")
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()

    if not args.skip_download:
        download(args.data_dir)
    units = load_dockets(args.data_dir)
    dockets = set(units)
    features = scan_features(args.data_dir, dockets)
    comments, rules = scan_raw_text(args.data_dir, dockets, args.out_dir)
    rows = build_table(units, features, comments, rules)

    table_path = Path(args.out_dir).parent / "candidates.csv"
    with open(table_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {table_path}")
    report(rows, comments)


if __name__ == "__main__":
    main()
