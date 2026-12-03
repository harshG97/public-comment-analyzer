"""Choose the dev and test dockets.

Loads every usable docket through the real loader (so the token cap and
truncation counts are the ones the pipeline will see), builds the pool, and
draws a sample stratified by agency with a fixed seed.

Writes configs/dockets/pool.csv, dev.txt, test_provisional.txt and reserve.txt, plus the
project-scope subsets eval_small.txt and dev_small.txt,
and caches DOCKET's per-comment labels in data/labels/features_pool.jsonl.
The test list is provisional until Reference A is built: dockets that yield
fewer than 3 reference items are swapped for reserves.

Usage, from the project root:

    python scripts/select_dockets.py
"""
import argparse
import csv
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.docket_labels import attach_labels, load_comment_features, save_features  # noqa: E402
from pca.data.mirrulations import MirrulationsStore  # noqa: E402
from pca.text import approx_tokens  # noqa: E402

SEED = 20261202


def usable_dockets(report_csv):
    usable = []
    with open(report_csv, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            has_reference = (
                int(row["n_response_markers"]) >= 5
                or int(row["n_commenter_mentions"]) >= 10
                or int(row["n_stance_markers"]) >= 5
            )
            if float(row["coverage"]) >= 0.9 and int(row["final_rule_chars"]) >= 5000 and has_reference:
                usable.append((row["docket_id"], int(row["n_final_rule_docs"])))
    return usable


def quotas(pool_by_agency, total, max_share):
    """Seats per agency, proportional to pool size, with one agency share capped."""
    sizes = {agency: len(items) for agency, items in pool_by_agency.items()}
    seats = {agency: 0 for agency in sizes}
    cap = {agency: min(size, int(total * max_share)) for agency, size in sizes.items()}
    for _ in range(total):
        open_agencies = [a for a in sizes if seats[a] < cap[a]]
        if not open_agencies:
            break
        # give the next seat to the agency furthest below its proportional share
        best = max(open_agencies, key=lambda a: (sizes[a] / (seats[a] + 1), a))
        seats[best] += 1
    return seats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", default="data/mirrulations_report.csv")
    parser.add_argument("--features", default="data/docket/feature_analysis_summary.csv.gz")
    parser.add_argument("--mirror", default="data/mirrulations")
    parser.add_argument("--out", default="configs/dockets")
    parser.add_argument("--max-tokens", type=int, default=8000)
    parser.add_argument("--min-comments", type=int, default=8)
    parser.add_argument("--max-comments", type=int, default=40)
    parser.add_argument("--max-truncated-share", type=float, default=0.25)
    parser.add_argument("--dev", type=int, default=10)
    parser.add_argument("--test", type=int, default=75)
    parser.add_argument("--max-agency-share", type=float, default=0.34)
    parser.add_argument("--max-final-rules", type=int, default=2)
    parser.add_argument("--eval-small", type=int, default=20, help="size of the project-scope evaluation subset")
    parser.add_argument("--dev-small", type=int, default=5, help="size of the project-scope dev subset")
    args = parser.parse_args()

    usable = usable_dockets(args.report)
    final_rule_docs = dict(usable)
    dockets = [docket_id for docket_id, _ in usable]
    print(f"usable dockets: {len(dockets)}")
    features = load_comment_features(args.features, dockets)
    save_features(features, "data/labels/features_pool.jsonl")
    print(f"cached labels for {len(features)} comments in data/labels/features_pool.jsonl")

    store = MirrulationsStore(args.mirror)
    rows = []
    for docket_id in dockets:
        docket = store.load_docket(docket_id, max_tokens_per_comment=args.max_tokens, load_rules=False)
        labelled = attach_labels(docket, features)
        truncated = sum(c.truncated for c in docket.comments)
        count = len(docket.comments)
        rows.append({
            "docket_id": docket_id,
            "agency": docket.agency,
            "n_comments": count,
            "n_labelled": labelled,
            "n_unreadable": len(docket.unreadable_comments),
            "n_truncated": truncated,
            "tokens": sum(approx_tokens(c.text) for c in docket.comments),
            "n_final_rule_docs": final_rule_docs[docket_id],
            # More than two final rules means a long-running docket, where comments
            # cannot be tied to one rule's response section.
            "in_pool": int(
                args.min_comments <= count <= args.max_comments
                and truncated <= args.max_truncated_share * count
                and final_rule_docs[docket_id] <= args.max_final_rules
            ),
            "split": "",
        })

    pool = [r for r in rows if r["in_pool"]]
    by_agency = defaultdict(list)
    for row in sorted(pool, key=lambda r: r["docket_id"]):
        by_agency[row["agency"]].append(row)
    rng = random.Random(SEED)
    for items in by_agency.values():
        rng.shuffle(items)

    seats = quotas(by_agency, args.dev + args.test, args.max_agency_share)
    chosen = [row for agency, items in by_agency.items() for row in items[: seats[agency]]]
    # dev: spread across agencies, largest agencies first, one docket at a time
    dev, order = [], sorted(by_agency, key=lambda a: -seats[a])
    position = Counter()
    while len(dev) < args.dev:
        progressed = False
        for agency in order:
            picked = by_agency[agency][: seats[agency]]
            if position[agency] < len(picked) and len(dev) < args.dev and seats[agency] - position[agency] > 1:
                dev.append(picked[-1 - position[agency]])
                position[agency] += 1
                progressed = True
        if not progressed:
            break
    dev_ids = {r["docket_id"] for r in dev}
    for row in chosen:
        row["split"] = "dev" if row["docket_id"] in dev_ids else "test"
    for row in pool:
        if not row["split"]:
            row["split"] = "reserve"

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "pool.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: r["docket_id"]))
    for name, split in (("dev.txt", "dev"), ("test_provisional.txt", "test"), ("reserve.txt", "reserve")):
        ids = sorted(r["docket_id"] for r in rows if r["split"] == split)
        (out / name).write_text("\n".join(ids) + "\n", encoding="utf-8")

    # Project-scope subsets: a stratified slice of the test list and the first few dev dockets.
    test_by_agency = defaultdict(list)
    for agency, items in by_agency.items():
        test_by_agency[agency] = [r for r in items[: seats[agency]] if r["split"] == "test"]
    small_seats = quotas(test_by_agency, args.eval_small, args.max_agency_share)
    eval_small = [r for agency, items in test_by_agency.items() for r in items[: small_seats[agency]]]
    dev_small = dev[: args.dev_small]
    (out / "eval_small.txt").write_text(
        "\n".join(sorted(r["docket_id"] for r in eval_small)) + "\n", encoding="utf-8")
    (out / "dev_small.txt").write_text(
        "\n".join(sorted(r["docket_id"] for r in dev_small)) + "\n", encoding="utf-8")

    def describe(label, selected):
        comments = sum(r["n_comments"] for r in selected)
        cut = sum(r["n_truncated"] for r in selected)
        print(f"{label}: dockets={len(selected)} comments={comments} "
              f"tokens={sum(r['tokens'] for r in selected) / 1e6:.2f}M "
              f"truncated={cut} ({100 * cut / max(comments, 1):.0f}%) "
              f"labelled={sum(r['n_labelled'] for r in selected)} "
              f"unreadable={sum(r['n_unreadable'] for r in selected)}")
        print(f"   agencies: {Counter(r['agency'] for r in selected).most_common()}")

    describe("all usable", rows)
    describe("pool", pool)
    describe("dev", [r for r in rows if r["split"] == "dev"])
    describe("test (provisional)", [r for r in rows if r["split"] == "test"])
    describe("reserve", [r for r in rows if r["split"] == "reserve"])
    describe("eval_small (project scope)", eval_small)
    describe("dev_small (project scope)", dev_small)


if __name__ == "__main__":
    main()
