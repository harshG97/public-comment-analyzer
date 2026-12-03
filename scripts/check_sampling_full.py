"""Check sampling at full scale, on a docket whose short typed comments were all read (scripts/read_short.py).

Draws --seeds samples of --sample short typed comments, at random and stratified over --strata embedding groups
with each of --embed-models, and compares every sample with the full read. The measures are in
pca/evaluation/full_sample.py and use no embeddings:

- stance error: mean absolute difference between the estimated and true shares of comments by main stance, in
  points, and the worst single difference over all seeds
- covered: the share of claims that have a matching claim in the sample, by support (the number of comments
  making a matching claim; a stand-in for how many commenters made the point)
- count error: |estimated - true| / true support, over the claims the sample covers, by support. This is what an
  "about N" count in a sampled report would get wrong.

Usage, from the project root:

    python scripts/check_sampling_full.py ICEB-2025-0001 --embed-models minilm gemma harrier
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.evaluation import full_sample  # noqa: E402
from pca.steps import sampling  # noqa: E402

BINS = [(1, 1, "1"), (2, 5, "2-5"), (6, 20, "6-20"), (21, 100, "21-100"), (101, 10**9, "101+")]
COUNTED = ["6-20", "21-100", "101+"]   # supports large enough for a count error to mean something


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("docket")
    parser.add_argument("--name", default="full_short")
    parser.add_argument("--runs", default="data/runs")
    parser.add_argument("--sample", type=int, default=sampling.SAMPLE_SIZE)
    parser.add_argument("--seeds", type=int, default=50)
    parser.add_argument("--strata", type=int, default=10)
    parser.add_argument("--embed-models", nargs="*", default=["minilm"], help="minilm, gemma, harrier; none for random only")
    parser.add_argument("--threshold", type=float, default=0.5, help="TF-IDF cosine at which two claims match")
    args = parser.parse_args(argv)
    import numpy as np

    base = Path(args.runs) / args.name / args.docket
    ids = sorted(json.loads((base / "short_pool.json").read_text(encoding="utf-8")))
    index_of = {c: i for i, c in enumerate(ids)}
    claims = [json.loads(line) for line in open(base / "short_haiku.jsonl", encoding="utf-8") if line.strip()]
    claims = [c for c in claims if c["comment_id"] in index_of]
    print(f"{args.docket}: {len(ids):,} short typed comments, {len(claims):,} claims from "
          f"{len({c['comment_id'] for c in claims}):,} of them; samples of {args.sample:,}, {args.seeds} seeds")

    start = time.time()
    matrix = full_sample.match_matrix([c["text"] for c in claims], [index_of[c["comment_id"]] for c in claims],
                                      len(ids), args.threshold, [c["stance"] for c in claims])
    support = full_sample.support(matrix)
    in_bin = {name: (support >= lo) & (support <= hi) for lo, hi, name in BINS}
    print(f"claims matched in {time.time() - start:.0f}s. Claims by support: "
          + ", ".join(f"{name}: {int(mask.sum()):,}" for name, mask in in_bin.items()))
    truth = full_sample.stance_shares(claims)
    print("true shares by main stance: " + ", ".join(f"{s} {100 * v:.1f}%" for s, v in sorted(truth.items())))

    variants = [("random", None)]
    if args.embed_models:
        docket = load_labelled_docket(args.docket)
        text_of = {c.comment_id: c.text for c in docket.comments}
        from pca.embed import Embedder, kmeans
        for model in args.embed_models:
            start = time.time()
            vectors = Embedder(model).embed([text_of[i] for i in ids])
            print(f"embedded with {model} in {time.time() - start:.0f}s")
            variants.append((f"strat-{model}", (vectors, kmeans)))

    header = (f"\n{'variant':14} | {'stance error':>12} {'(worst)':>8} | covered: "
              + " ".join(f"{name:>7}" for _, _, name in BINS)
              + " | count error, median (90th pct) at support: " + "  ".join(f"{name:>13}" for name in COUNTED))
    print(header)
    for name, grouping in variants:
        stance, worst = [], 0.0
        covered = {b: [] for b in in_bin}
        errors = {b: [] for b in COUNTED}
        for seed in range(args.seeds):
            labels = None
            if grouping is not None:
                vectors, kmeans = grouping
                labels = kmeans(vectors, args.strata, f"{args.docket}/full{args.strata}/{seed}")
            drawn = sampling.draw(ids, args.sample, f"{args.docket}/full/{seed}", labels)
            shares = full_sample.stance_shares([c for c in claims if c["comment_id"] in drawn], lambda i: drawn[i])
            diffs = [abs(shares.get(s, 0) - truth.get(s, 0)) for s in set(shares) | set(truth)]
            stance.append(100 * statistics.mean(diffs))
            worst = max(worst, 100 * max(diffs))
            hit, estimate = full_sample.coverage(matrix, {index_of[i]: w for i, w in drawn.items()}, len(ids))
            for b, mask in in_bin.items():
                if mask.any():
                    covered[b].append(float(hit[mask].mean()))
                if b in errors:
                    chosen = mask & hit
                    errors[b] += list(np.abs(estimate[chosen] - support[chosen]) / support[chosen])

        def counted(values):
            if not values:
                return f"{'-':>13}"
            values = sorted(values)
            return f"{100 * statistics.median(values):5.0f}% ({100 * values[int(0.9 * (len(values) - 1))]:4.0f}%)"

        print(f"{name:14} | {statistics.mean(stance):11.2f}  {worst:8.2f} | covered: "
              + " ".join(f"{100 * statistics.mean(covered[b]):6.1f}%" if covered[b] else f"{'-':>7}" for _, _, b in BINS)
              + " | " + " " * 43 + "  ".join(counted(errors[b]) for b in COUNTED))
    print("\nstance error: in points, mean over seeds; worst: largest single difference in any seed.")
    print("covered: share of claims with a matching claim in the sample, by support (comments making a matching claim).")
    print("count error: |estimated - true| / true support, over covered claims; what an \"about N\" count gets wrong.")


if __name__ == "__main__":
    main()
