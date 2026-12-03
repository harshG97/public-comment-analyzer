"""Read every short typed comment of a large docket with the Haiku reader, to check sampling at full scale.

A sampled docket reads only a sample of its short typed comments (sampling.SAMPLE_SIZE). This reads all of them,
so that scripts/check_sampling_full.py can draw many samples from the claims and compare them with the truth.
Comments read before, by an earlier sample or slice, come from the cache at no cost.

Usage, from the project root:

    python scripts/read_short.py ICEB-2025-0001 --dry-run     # count the calls and project the cost
    python scripts/read_short.py ICEB-2025-0001

Writes data/runs/<name>/<docket>/short_pool.json (the comments) and short_haiku.jsonl (their claims).
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.budgets import BUDGETS  # noqa: E402
from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.llm import HAIKU, LLM  # noqa: E402
from pca.steps import reader, sampling  # noqa: E402
from pca.store import Store  # noqa: E402


async def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("docket")
    parser.add_argument("--name", default="full_short", help="folder under data/runs/ for the results")
    parser.add_argument("--bucket", choices=sorted(BUDGETS), default="featured")
    parser.add_argument("--mode", choices=["live", "batch"], default="batch")
    parser.add_argument("--cache", default=".cache/pca.db")
    parser.add_argument("--runs", default="data/runs")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    batch = args.mode == "batch"

    docket = load_labelled_docket(args.docket)
    pool = sampling.parts_of(docket).short_typed
    short = sampling.subset(docket, pool)
    requests = reader.build_requests(short, HAIKU)
    flat = list(reader.flatten(requests))
    llm = LLM(Store(args.cache), bucket=args.bucket, budget_usd=BUDGETS[args.bucket])
    print(f"{args.docket}: {len(docket.comments):,} comments, {len(pool):,} short typed, {len(flat):,} reader calls")
    print(f"projected ${llm.projected_cost(flat, batch=batch):.2f} ({args.mode}; calls already cached cost nothing); "
          f"bucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        return

    results, failed = await llm.run_all(flat, batch)
    output = reader.collect(short, HAIKU, requests, results)
    base = Path(args.runs) / args.name / args.docket
    base.mkdir(parents=True, exist_ok=True)
    (base / "short_pool.json").write_text(json.dumps(pool, indent=0), encoding="utf-8")
    with open(base / "short_haiku.jsonl", "w", encoding="utf-8") as handle:
        for claims in output.claims.values():
            for claim in claims:
                handle.write(claim.model_dump_json() + "\n")
    count = sum(len(c) for c in output.claims.values())
    print(f"{count:,} claims from {len(output.claims):,} comments, written to {base}")
    if failed or output.failed:
        print(f"WARNING: {len(output.failed)} comments could not be read ({len(failed)} calls failed twice). "
              "The check leaves them out.")


if __name__ == "__main__":
    asyncio.run(main())
