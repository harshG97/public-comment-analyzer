"""Download the DOCKET label files the evaluation needs (about 30 MB).

Usage, from the project root:

    python scripts/download_labels.py
"""
from huggingface_hub import hf_hub_download

REPO_ID = "docket-dataset-bench/docket-bench"
FILES = [
    "benchmark/benchmark_dockets_558.jsonl",
    "benchmark/proposed_rule_provisions_558.jsonl",
    "benchmark/real_claims_matched_to_provisions_558.jsonl.gz",
    "benchmark/commenter_org_type_lookup_558.csv.gz",
    "validation/nader_final_report.md",
]

if __name__ == "__main__":
    for name in FILES:
        path = hf_hub_download(REPO_ID, name, repo_type="dataset", local_dir="data/docket")
        print(f"ok  {path}")
