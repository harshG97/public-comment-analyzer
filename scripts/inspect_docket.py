"""Peek at the DOCKET release on Hugging Face without downloading it.

Streams only the first record of each file and prints field names and
truncated values. Usage, from the project root:

    python scripts/inspect_docket.py > docket_schema.txt 2>&1
"""
import csv
import gzip
import io
import json
import sys

from huggingface_hub import HfFileSystem

REPO = "datasets/docket-dataset-bench/docket-bench"
fs = HfFileSystem()
csv.field_size_limit(sys.maxsize)


def short(value, limit=160):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = text.replace("\n", "\\n")
    return text if len(text) <= limit else f"{text[:limit]}... [{len(text)} chars]"


def open_text(path):
    raw = fs.open(f"{REPO}/{path}", "rb")
    if path.endswith(".gz"):
        raw = gzip.GzipFile(fileobj=raw)
    return io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")


def response_keys(obj, prefix=""):
    """Collect any nested key that mentions responses."""
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            name = f"{prefix}{key}"
            if "respon" in key.lower():
                found.append(name)
            found += response_keys(value, name + ".")
    elif isinstance(obj, list) and obj:
        found += response_keys(obj[0], prefix + "[0].")
    return found


def peek_jsonl(path, records=1):
    print(f"\n=== {path}")
    try:
        with open_text(path) as handle:
            for _ in range(records):
                line = handle.readline()
                if not line:
                    break
                record = json.loads(line)
                if isinstance(record, dict):
                    for key, value in record.items():
                        print(f"  {key}: {short(value)}")
                    hits = response_keys(record)
                    if hits:
                        print(f"  >> response-related keys: {hits}")
                else:
                    print(f"  {short(record, 400)}")
                print("  --")
    except Exception as error:  # keep going so one bad file does not stop the run
        print(f"  ERROR: {type(error).__name__}: {error}")


def peek_csv(path, rows=1):
    print(f"\n=== {path}")
    try:
        with open_text(path) as handle:
            reader = csv.reader(handle)
            header = next(reader)
            print(f"  columns ({len(header)}): {header}")
            for _ in range(rows):
                row = next(reader, None)
                if row is None:
                    break
                for name, value in zip(header, row):
                    print(f"  {name}: {short(value)}")
                print("  --")
    except Exception as error:
        print(f"  ERROR: {type(error).__name__}: {error}")


def show_text(path, limit=6000):
    print(f"\n=== {path}")
    try:
        with open_text(path) as handle:
            print(handle.read(limit))
    except Exception as error:
        print(f"  ERROR: {type(error).__name__}: {error}")


if __name__ == "__main__":
    # Benchmark population
    peek_jsonl("benchmark/benchmark_dockets_558.jsonl", records=2)
    peek_jsonl("benchmark/proposed_rule_provisions_558.jsonl")
    peek_jsonl("benchmark/real_claims_matched_to_provisions_558.jsonl.gz", records=2)
    peek_csv("benchmark/commenter_org_type_lookup_558.csv.gz", rows=2)

    # Where are the agency responses? These are the candidates.
    peek_jsonl("deontic_units/analysis_dataset_audited_v3.jsonl")
    peek_jsonl("deontic_units/comment_anticipation_benchmark_gpt5mini.jsonl")
    peek_jsonl("deontic_units/match2_llm_labeled.jsonl")
    peek_jsonl("deontic_units/modification_change_types_v4.jsonl")
    peek_csv("feature_analysis_summary.csv.gz")
    peek_jsonl("derived/real_comment_taxonomy_llama_v3_deduped.jsonl")

    # Raw text and IDs
    peek_csv("raw_text/bulk_downloads_all_text.csv")
    peek_csv("raw_text/public_submissions_all_text.csv")
    peek_csv("raw_text/proposed_rules_all_text.csv")
    peek_csv("raw_text/rules_all_text.csv")

    # Form-letter clusters and the comment-to-cluster mapping
    peek_jsonl("dedup/cms/cms_2022_2023/public_submission_all_text__dedup_clusters.jsonl")
    peek_csv("dedup/cms/cms_2022_2023/public_submission_all_text__dedup_mapper.csv.gz", rows=2)

    # Released judge labels
    peek_jsonl("benchmark_runs/gpt-5-mini_vanilla/pair_judgments.jsonl.gz", records=2)

    # Human validation set
    show_text("validation/nader_final_report.md")
    show_text("validation/nader_final_metrics.json")
