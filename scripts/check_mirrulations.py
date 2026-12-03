"""Check 3: can Mirrulations supply the text that the DOCKET release lacks?

For every benchmark docket with a manageable number of comment clusters, this
downloads the docket's text files from the public Mirrulations bucket (no AWS
account needed) and reports:
  - what share of DOCKET's comment IDs are present, and how much text they hold
  - whether a final rule is present and how much response-to-comments text it has

Needs: pip install boto3. Run check 2 (build_candidates.py) first.
Usage, from the project root:

    python scripts/check_mirrulations.py > mirrulations_report.txt 2>&1
"""
import argparse
import csv
import gzip
import html
import json
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BUCKET = "mirrulations"
MAX_FILE_BYTES = 20_000_000
TAG = re.compile(r"<[^>]+>")
RESPONSE_MARK = re.compile(r"\b(?:Our |Agency |FAA |EPA |CMS |FDA )?[Rr]esponse\s*:")
COMMENTER_MARK = re.compile(r"\b[Cc]ommenters?\b")
STANCE_MARK = re.compile(
    r"\b(?:We|The FAA|FAA|EPA|The EPA|The Agency|CMS|FDA|The Service|APHIS|AMS)\s+"
    r"(?:partially\s+)?(?:agrees?|disagrees?|concurs?|do(?:es)? not agree)\b"
)

csv.field_size_limit(sys.maxsize)


def agency_of(docket_id):
    return docket_id.split("-")[0]


def select_dockets(candidates_csv, low, high):
    with open(candidates_csv, encoding="utf-8") as handle:
        return [r["docket_id"] for r in csv.DictReader(handle) if low <= int(r["n_clusters"] or 0) <= high]


def docket_document_ids(feature_file, dockets):
    wanted, ids = set(dockets), defaultdict(set)
    with gzip.open(feature_file, "rt", encoding="utf-8", errors="replace", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("Docket ID") in wanted:
                ids[row["Docket ID"]].add(row.get("Document ID"))
    return ids


def download_docket(client, docket, out_dir):
    """Download the text and derived-text files for one docket. Returns files fetched."""
    agency, fetched = agency_of(docket), 0
    prefixes = [
        f"raw-data/{agency}/{docket}/text-{docket}/",
        f"derived-data/{agency}/{docket}/",
    ]
    paginator = client.get_paginator("list_objects_v2")
    for prefix in prefixes:
        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix):
            for item in page.get("Contents", []):
                if item["Size"] > MAX_FILE_BYTES or item["Key"].endswith("/"):
                    continue
                target = Path(out_dir) / item["Key"]
                if target.exists() and target.stat().st_size == item["Size"]:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                client.download_file(BUCKET, item["Key"], str(target))
                fetched += 1
    return fetched


def attributes(path):
    try:
        obj = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}
    data = obj.get("data") if isinstance(obj, dict) else None
    if isinstance(data, dict) and isinstance(data.get("attributes"), dict):
        return data["attributes"]
    return obj.get("attributes", {}) if isinstance(obj, dict) else {}


def plain_text(path):
    raw = Path(path).read_text(encoding="utf-8", errors="replace")
    return re.sub(r"\s+", " ", html.unescape(TAG.sub(" ", raw)))


def analyze_docket(docket, expected_ids, out_dir):
    agency = agency_of(docket)
    text_dir = Path(out_dir) / f"raw-data/{agency}/{docket}/text-{docket}"
    derived_dir = Path(out_dir) / f"derived-data/{agency}/{docket}"

    comment_files = {p.stem: p for p in (text_dir / "comments").glob("*.json")}
    typed_chars = sum(len(attributes(p).get("comment") or "") for p in comment_files.values())
    attachment_chars = sum(p.stat().st_size for p in derived_dir.rglob("*_extracted.txt"))

    final_chars, final_docs, proposed_docs = 0, 0, 0
    marks = Counter()
    for doc_json in (text_dir / "documents").glob("*.json"):
        doc_type = (attributes(doc_json).get("documentType") or "").strip()
        content = doc_json.with_name(doc_json.stem + "_content.htm")
        if doc_type == "Proposed Rule":
            proposed_docs += 1
        if doc_type != "Rule":
            continue
        final_docs += 1
        if content.exists():
            text = plain_text(content)
            final_chars += len(text)
            marks["response"] += len(RESPONSE_MARK.findall(text))
            marks["commenter"] += len(COMMENTER_MARK.findall(text))
            marks["stance"] += len(STANCE_MARK.findall(text))

    present = len(expected_ids & set(comment_files))
    return {
        "docket_id": docket,
        "agency": agency,
        "docket_comment_ids": len(expected_ids),
        "mirror_comment_files": len(comment_files),
        "coverage": round(present / len(expected_ids), 3) if expected_ids else 0.0,
        "typed_comment_chars": typed_chars,
        "attachment_text_chars": attachment_chars,
        "n_final_rule_docs": final_docs,
        "n_proposed_rule_docs": proposed_docs,
        "final_rule_chars": final_chars,
        "n_response_markers": marks["response"],
        "n_commenter_mentions": marks["commenter"],
        "n_stance_markers": marks["stance"],
    }


def is_usable(row):
    has_reference = (
        row["n_response_markers"] >= 5 or row["n_commenter_mentions"] >= 10 or row["n_stance_markers"] >= 5
    )
    return row["coverage"] >= 0.9 and row["final_rule_chars"] >= 5000 and has_reference


def report(rows):
    print(f"\ndockets checked: {len(rows)}")
    print(f"found in Mirrulations (any comment file): {sum(r['mirror_comment_files'] > 0 for r in rows)}")
    print(f"with 90%+ of DOCKET's comment IDs present: {sum(r['coverage'] >= 0.9 for r in rows)}")
    print(f"with a final rule document: {sum(r['n_final_rule_docs'] > 0 for r in rows)}")
    print(f"with final rule text over 5,000 chars: {sum(r['final_rule_chars'] >= 5000 for r in rows)}")
    print(f"with signs of a response-to-comments section: "
          f"{sum(r['n_response_markers'] >= 5 or r['n_commenter_mentions'] >= 10 or r['n_stance_markers'] >= 5 for r in rows)}")

    usable = [r for r in rows if is_usable(r)]
    typed = sum(r["typed_comment_chars"] for r in usable)
    attached = sum(r["attachment_text_chars"] for r in usable)
    print(f"\nUSABLE DOCKETS (comments present, final rule with responses): {len(usable)}")
    print(f"  comments in them: {sum(r['docket_comment_ids'] for r in usable)}")
    print(f"  typed comment text: {typed:,} chars (about {typed // 4:,} tokens)")
    print(f"  attachment text:    {attached:,} chars (about {attached // 4:,} tokens)")
    print(f"  by agency: {Counter(r['agency'] for r in usable).most_common()}")

    print("\nfirst 20 usable dockets:")
    for row in usable[:20]:
        print(f"  {row['docket_id']}: comments={row['docket_comment_ids']} final_rule_chars={row['final_rule_chars']} "
              f"response={row['n_response_markers']} commenter={row['n_commenter_mentions']} "
              f"stance={row['n_stance_markers']}")
    missing = [r["docket_id"] for r in rows if r["mirror_comment_files"] == 0]
    print(f"\nnot found in Mirrulations ({len(missing)}), first 15: {missing[:15]}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", default="data/candidates.csv")
    parser.add_argument("--features", default="data/docket/feature_analysis_summary.csv.gz")
    parser.add_argument("--out-dir", default="data/mirrulations")
    parser.add_argument("--min-clusters", type=int, default=5)
    parser.add_argument("--max-clusters", type=int, default=100)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--limit", type=int, default=0, help="only check the first N dockets")
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()

    dockets = select_dockets(args.candidates, args.min_clusters, args.max_clusters)
    if args.limit:
        dockets = dockets[: args.limit]
    print(f"dockets selected ({args.min_clusters} to {args.max_clusters} clusters): {len(dockets)}", flush=True)
    expected = docket_document_ids(args.features, dockets)

    if not args.skip_download:
        import boto3
        from botocore import UNSIGNED
        from botocore.config import Config

        client = boto3.client(
            "s3", region_name="us-east-1",
            config=Config(signature_version=UNSIGNED, max_pool_connections=args.workers * 2),
        )

        def fetch(docket):
            try:
                return docket, download_docket(client, docket, args.out_dir), None
            except Exception as error:  # report and continue with the other dockets
                return docket, 0, f"{type(error).__name__}: {error}"

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for count, (docket, fetched, error) in enumerate(pool.map(fetch, dockets), start=1):
                if error:
                    print(f"  {docket}: {error}", flush=True)
                if count % 50 == 0:
                    print(f"  downloaded {count} of {len(dockets)} dockets", flush=True)

    rows = [analyze_docket(d, expected.get(d, set()), args.out_dir) for d in dockets]
    table = Path(args.out_dir).parent / "mirrulations_report.csv"
    with open(table, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {table}")
    report(rows)


if __name__ == "__main__":
    main()
