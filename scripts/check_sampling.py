"""Test sampling on dockets that were read in full, without calling a model.

For each docket, the plan of a sampled docket is drawn (pca/steps/sampling.py, forced under the threshold),
and the claims that plan would have produced are taken from the full run: Haiku's claims for every comment
read, Sonnet's for the comments Sonnet reads. The estimates are then compared with the full run:

- shares of comments by main stance: estimated against true, in percentage points
- the agency's points: how many are still found, and for those found, the estimated number of comments
  making each against the true number

Short typed comments are sampled at --share of the pool (at least --min), since these dockets are small.
The real setting samples 1,000, so its errors are smaller than these for the same docket.

Usage, from the project root:

    python scripts/check_sampling.py --lists eval_mixed scale_small --seeds 10
    python scripts/check_sampling.py --lists eval_mixed scale_small --seeds 10 --strata 5    # also stratified
    python scripts/check_sampling.py --seeds 10 --strata 5 --embed-models minilm gemma harrier   # one row per model
"""
import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.evaluation.reference import scored  # noqa: E402
from pca.schemas import ReferenceClaim  # noqa: E402
from pca.steps import sampling  # noqa: E402


def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def stance_shares(claims, weight) -> dict[str, float]:
    by_comment: dict[str, Counter] = {}
    for claim in claims:
        by_comment.setdefault(claim["comment_id"], Counter())[claim["stance"]] += 1
    shares = Counter()
    for comment_id, votes in by_comment.items():
        shares[votes.most_common(1)[0][0]] += weight(comment_id)
    total = sum(shares.values()) or 1
    return {stance: n / total for stance, n in shares.items()}


def point_counts(matches, claims_by_id, weight) -> dict[str, float]:
    counts = {}
    for m in matches:
        comments = {claims_by_id[c]["comment_id"] for c in m["same"] if c in claims_by_id}
        if comments:
            counts[m["reference_id"]] = sum(weight(c) for c in comments)
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lists", nargs="+", default=["eval_mixed", "scale_small"])
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--share", type=float, default=0.3, help="share of short typed comments sampled")
    parser.add_argument("--min", type=int, default=15, help="sample at least this many")
    parser.add_argument("--min-pool", type=int, default=30, help="skip dockets with fewer short typed comments than this")
    parser.add_argument("--strata", type=int, default=0,
                        help="also draw stratified samples over this many embedding groups, and compare (needs .[embed])")
    parser.add_argument("--embed-models", nargs="+", default=["minilm"],
                        help="with --strata, the embedding models to compare: minilm, gemma, harrier (pca/embed.py)")
    args = parser.parse_args()
    variants = [("random", 0, None)]
    if args.strata:
        from pca.embed import Embedder
        variants += [(f"strat-{m}", args.strata, Embedder(m)) for m in args.embed_models]

    print(f"{'docket':24} {'variant':14} {'cmts':>5} {'pool':>5} {'sample':>6} | {'stance error, pts':>17} {'(worst)':>8} | "
          f"{'agency pts found':>16} {'kept':>6} | {'count error':>11} {'(90th pct)':>10}")
    pooled = {name: Counter() for name, _, _ in variants}
    all_errors = {name: [] for name, _, _ in variants}
    all_stance = {name: [] for name, _, _ in variants}
    for name in args.lists:
        for d in Path(f"configs/dockets/{name}.txt").read_text().split():
            base = Path("data/runs") / name / d
            docket = load_labelled_docket(d)
            haiku = read_jsonl(base / "haiku_reader.jsonl")
            sonnet = read_jsonl(base / "sonnet_reader.jsonl")
            every = {c["claim_id"]: c for c in haiku + sonnet}
            references = {r.claim_id for r in scored([ReferenceClaim(**r) for r in read_jsonl(f"data/reference/{d}.jsonl")])}
            matches = [m for m in read_jsonl(base / "matches.jsonl") if m["judged"] and m["reference_id"] in references]
            true_shares = stance_shares(list(every.values()), lambda c: 1.0)
            true_counts = point_counts(matches, every, lambda c: 1.0)

            probe = sampling.make_plan(docket, sample_size=10**9, force=True)
            pool = probe.parts["short typed"][0]
            if pool < args.min_pool:
                continue
            size = max(args.min, round(args.share * pool))
            for variant, strata, embedder in variants:
                stance_err, worst, found, errors = [], 0.0, [], []
                for seed in range(args.seeds):
                    plan = sampling.make_plan(docket, sample_size=size, force=True, seed=f"/check{seed}",
                                              strata=strata, embedder=embedder)
                    read, by_sonnet = set(plan.read), set(plan.sonnet)
                    kept = {i: c for i, c in every.items()
                            if c["comment_id"] in read and ("claude-haiku" in i or c["comment_id"] in by_sonnet)}
                    w = lambda c, weights=plan.weights: weights.weight.get(c, 1.0)  # noqa: E731
                    shares = stance_shares(list(kept.values()), w)
                    diffs = [abs(shares.get(s, 0) - true_shares.get(s, 0)) for s in set(shares) | set(true_shares)]
                    stance_err.append(100 * statistics.mean(diffs))
                    worst = max(worst, 100 * max(diffs))
                    counts = point_counts(matches, kept, w)
                    found.append(len(counts))
                    errors += [abs(counts[r] - true_counts[r]) / true_counts[r] for r in counts]
                errors.sort()
                q90 = errors[int(0.9 * (len(errors) - 1))] if errors else 0
                print(f"{d:24} {variant:14} {len(docket.comments):5} {pool:5} {size:6} | {statistics.mean(stance_err):17.1f} "
                      f"{worst:8.1f} | {len(true_counts):16} {100 * statistics.mean(found) / max(len(true_counts), 1):5.1f}% | "
                      f"{100 * statistics.median(errors) if errors else 0:10.0f}% {100 * q90:9.0f}%")
                pooled[variant].update(points=len(true_counts) * args.seeds, found=sum(found))
                all_errors[variant] += errors
                all_stance[variant] += stance_err
    print()
    for variant, _, _ in variants:
        errors = sorted(all_errors[variant])
        print(f"{variant:14} over all dockets: agency points kept {100 * pooled[variant]['found'] / max(pooled[variant]['points'], 1):.1f}%, "
              f"stance error {statistics.mean(all_stance[variant]):.1f} points on average, "
              f"count error median {100 * statistics.median(errors):.0f}%, 90th percentile {100 * errors[int(0.9 * (len(errors) - 1))]:.0f}%")
    print("stance error: mean absolute difference between estimated and true shares of comments by main stance.")
    print("count error: |estimated - true| / true number of comments making an agency point, over the points still found.")

if __name__ == "__main__":
    main()
