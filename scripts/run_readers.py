"""Run both readers over a list of dockets and merge their claims.

Writes data/runs/<list name>/<docket>/haiku.jsonl, sonnet.jsonl and merged.jsonl,
and prints one line per docket.

Usage, from the project root (needs ANTHROPIC_API_KEY):

    python scripts/run_readers.py --dockets configs/dockets/dev_small.txt --mode batch
    python scripts/run_readers.py --dockets configs/dockets/eval_small.txt --mode batch --bucket evaluation

Add --dry-run to see the projected cost without calling the API. Use --mode live
for immediate results at full price.
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.llm import HAIKU, LLM, SONNET  # noqa: E402
from pca.steps.merge import merge_claims  # noqa: E402
from pca.steps.reader import build_requests, collect  # noqa: E402
from pca.store import Store  # noqa: E402

BUDGETS = {"development": 10.0, "evaluation": 10.0}


def write_jsonl(path, claims):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for claim in claims:
            handle.write(claim.model_dump_json() + "\n")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dockets", required=True, help="file with one docket ID per line")
    parser.add_argument("--mode", choices=["live", "batch"], default="batch")
    parser.add_argument("--bucket", choices=sorted(BUDGETS), default="development")
    parser.add_argument("--out", default="data/runs")
    parser.add_argument("--cache", default=".cache/pca.db")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    docket_ids = Path(args.dockets).read_text().split()
    llm = LLM(Store(args.cache), bucket=args.bucket, budget_usd=BUDGETS[args.bucket])
    dockets = {docket_id: load_labelled_docket(docket_id) for docket_id in docket_ids}
    requests = {
        (docket_id, model): build_requests(docket, model)
        for docket_id, docket in dockets.items() for model in (HAIKU, SONNET)
    }
    everything = [request for group in requests.values() for parts in group.values() for request in parts]
    batch = args.mode == "batch"
    for model in (HAIKU, SONNET):
        subset = [r for r in everything if r.model == model]
        print(f"{model}: {len(subset)} calls, projected ${llm.projected_cost(subset, batch=batch):.2f} ({args.mode})")
    print(f"bucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        return

    results = await (llm.run_batch(everything) if batch else llm.call_many(everything))

    out = Path(args.out) / Path(args.dockets).stem
    header = (f"\n{'docket':26} {'cmts':>4} {'fail':>4} {'haiku':>5} {'sonnet':>6} {'merged':>6} "
              f"{'both':>5} {'only_h':>6} {'only_s':>6} {'stance':>6} {'bad_ids':>7}")
    print(header)
    totals = dict(comments=0, failed=0, haiku=0, sonnet=0, merged=0, both=0, only_h=0, only_s=0, stance=0, bad=0)
    for docket_id, docket in dockets.items():
        haiku = collect(docket, HAIKU, requests[(docket_id, HAIKU)], results)
        sonnet = collect(docket, SONNET, requests[(docket_id, SONNET)], results)
        merged, row = [], dict(both=0, only_h=0, only_s=0, stance=0)
        for comment in docket.comments:
            outcome = merge_claims(sonnet.claims.get(comment.comment_id, []), haiku.claims.get(comment.comment_id, []))
            merged.extend(outcome.claims)
            row["both"] += outcome.shared
            row["only_s"] += outcome.only_primary
            row["only_h"] += outcome.only_secondary
            row["stance"] += len(outcome.stance_conflicts)
        haiku_claims = [c for claims in haiku.claims.values() for c in claims]
        sonnet_claims = [c for claims in sonnet.claims.values() for c in claims]
        write_jsonl(out / docket_id / "haiku.jsonl", haiku_claims)
        write_jsonl(out / docket_id / "sonnet.jsonl", sonnet_claims)
        write_jsonl(out / docket_id / "merged.jsonl", merged)
        failed = len(set(haiku.failed) | set(sonnet.failed) | set(haiku.partial) | set(sonnet.partial))
        bad = haiku.dropped_sentence_ids + sonnet.dropped_sentence_ids
        print(f"{docket_id:26} {len(docket.comments):>4} {failed:>4} {len(haiku_claims):>5} {len(sonnet_claims):>6} "
              f"{len(merged):>6} {row['both']:>5} {row['only_h']:>6} {row['only_s']:>6} {row['stance']:>6} {bad:>7}")
        for key, value in dict(comments=len(docket.comments), failed=failed, haiku=len(haiku_claims),
                               sonnet=len(sonnet_claims), merged=len(merged), bad=bad, **row).items():
            totals[key] += value
    print(f"{'TOTAL':26} {totals['comments']:>4} {totals['failed']:>4} {totals['haiku']:>5} {totals['sonnet']:>6} "
          f"{totals['merged']:>6} {totals['both']:>5} {totals['only_h']:>6} {totals['only_s']:>6} "
          f"{totals['stance']:>6} {totals['bad']:>7}")
    print(f"\nwrote claims to {out}/")
    print("\nspend so far:")
    for line in llm.store.summary():
        print(f"  {line['bucket']:12} {line['purpose']:12} {line['model']:18} {line['mode']:12} "
              f"calls={line['calls']:<5} in={line['input_tokens']:<9} out={line['output_tokens']:<8} ${line['cost_usd']:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
