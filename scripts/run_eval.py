"""Run the evaluation on a list of dockets and print recall against Reference A.

Stage 1 runs the Haiku and Sonnet readers on every comment and the single-call
baseline on every docket. The baseline is given the same text as the readers. Stage 2 judges each reference point against each
source's claims. Every call is cached, so rerunning is free unless a prompt or
the text changed.

--all adds comparisons that were settled on the dev set and are off by default
to save money: the single call with every comment cut to 8,000 tokens (at
default effort, at low effort, and with Opus), and a second Sonnet reader that
goes provision by provision.

Needs Reference A to exist first (scripts/build_reference.py).

Usage, from the project root (needs ANTHROPIC_API_KEY):

    python scripts/run_eval.py --dockets configs/dockets/dev_small.txt
    python scripts/run_eval.py --dockets configs/dockets/eval_small.txt --bucket evaluation
    python scripts/run_eval.py --dockets configs/dockets/dev_small.txt --all

Add --dry-run to see the projected cost of stage 1 without calling the API.
"""
import argparse
import asyncio
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca import baselines  # noqa: E402
from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.evaluation import judge  # noqa: E402
from pca.evaluation.reference import scored  # noqa: E402
from pca.evaluation.sizes import GROUPS, group_of  # noqa: E402
from pca.evaluation.sizes import label as size_label  # noqa: E402
from pca.llm import HAIKU, LLM, SONNET  # noqa: E402
from pca.schemas import ReferenceClaim  # noqa: E402
from pca.steps import reader  # noqa: E402
from pca.steps.merge import merge_claims  # noqa: E402
from pca.store import Store  # noqa: E402

# The evaluation was planned at $10. It grew when large dockets were added (see select_eval_mixed.py).
BUDGETS = {"development": 10.0, "evaluation": 20.0}
SONNET_B = "sonnet-provision"  # the second Sonnet reader's name in claim IDs
SINGLE = "single sonnet full"  # the baseline that runs by default: one call, same text as the readers
CORE = [SINGLE, "haiku reader", "sonnet reader", "both readers"]
EVERYTHING = [*baselines.VARIANTS, "haiku reader", "sonnet reader", "sonnet reader B", "both readers", "two sonnets"]
MERGED = {"both readers", "two sonnets"}  # built from two sources, scored from their judgments
SHORT = {"single sonnet full": "1call-full", "single sonnet low": "1call-S-low", "single sonnet": "1call-S", "single opus": "1call-Opus",
         "haiku reader": "haiku", "sonnet reader": "sonnet", "sonnet reader B": "sonnet-B",
         "both readers": "haiku+son", "two sonnets": "son+son-B"}


def merge_docket(docket, primary, secondary):
    """Merge two readers comment by comment. Returns the claims and the agreement counts."""
    merged, counts = [], dict(shared=0, only_primary=0, only_secondary=0, stance_conflicts=0, duplicates=0)
    for comment in docket.comments:
        outcome = merge_claims(primary.claims.get(comment.comment_id, []), secondary.claims.get(comment.comment_id, []))
        merged.extend(outcome.claims)
        counts["shared"] += outcome.shared
        counts["only_primary"] += outcome.only_primary
        counts["only_secondary"] += outcome.only_secondary
        counts["stance_conflicts"] += len(outcome.stance_conflicts)
        counts["duplicates"] += outcome.duplicates_removed
    return merged, counts


def write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write((record.model_dump_json() if hasattr(record, "model_dump_json") else json.dumps(record)) + "\n")


def load_reference(docket_id):
    path = Path("data/reference") / f"{docket_id}.jsonl"
    if not path.exists():
        raise SystemExit(f"No Reference A for {docket_id}. Run scripts/build_reference.py first.")
    with open(path, encoding="utf-8") as handle:
        return scored([ReferenceClaim(**json.loads(line)) for line in handle if line.strip()])


async def run(llm, requests, batch):
    return await (llm.run_batch(requests) if batch else llm.call_many(requests))


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dockets", required=True, help="file with one docket ID per line")
    parser.add_argument("--mode", choices=["live", "batch"], default="batch")
    parser.add_argument("--bucket", choices=sorted(BUDGETS), default="development")
    parser.add_argument("--out", default="data/runs")
    parser.add_argument("--cache", default=".cache/pca.db")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--all", action="store_true", help="also run the comparisons settled on the dev set")
    args = parser.parse_args()
    batch = args.mode == "batch"
    CONFIGS = EVERYTHING if args.all else CORE
    variants = {label: v for label, v in baselines.VARIANTS.items() if label in CONFIGS}

    docket_ids = Path(args.dockets).read_text().split()
    llm = LLM(Store(args.cache), bucket=args.bucket, budget_usd=BUDGETS[args.bucket])
    dockets = {d: load_labelled_docket(d) for d in docket_ids}

    # ---- stage 1: readers and the single-call baseline ----
    reader_requests = {(d, m): reader.build_requests(docket, m) for d, docket in dockets.items() for m in (HAIKU, SONNET)}
    if args.all:
        reader_requests.update({(d, SONNET_B): reader.build_requests(docket, SONNET, "provision")
                                for d, docket in dockets.items()})
    single_requests = {
        (d, label): baselines.build_request(docket, model, defaults, cap)
        for d, docket in dockets.items() for label, (model, defaults, cap) in variants.items()
    }
    stage1 = [r for group in reader_requests.values() for r in reader.flatten(group)] + list(single_requests.values())
    in_parts = [(c.comment_id, len(parts), c.truncated) for d, docket in dockets.items() for c in docket.comments
                if len(parts := reader_requests[(d, SONNET)].get(c.comment_id, [])) > 1]
    print(f"{len(in_parts)} long comments are read in parts ({sum(n for _, n, _ in in_parts)} parts per reader); "
          f"{sum(cut for _, _, cut in in_parts)} of them are still cut at the read cap")
    largest = max(single_requests.items(), key=lambda item: len(item[1].user) + len(item[1].context))
    print(f"largest single-call prompt: about {(len(largest[1].user) + len(largest[1].context)) // 3050}K tokens "
          f"({largest[0][0]}, {largest[0][1]})")
    print(f"stage 1: {len(stage1)} calls, projected ${llm.projected_cost(stage1, batch=batch):.2f} ({args.mode}); "
          f"bucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        return
    references = {d: load_reference(d) for d in docket_ids}
    results = await run(llm, stage1, batch)

    out = Path(args.out) / Path(args.dockets).stem
    claims = {}
    stats = {}
    for d, docket in dockets.items():
        haiku = reader.collect(docket, HAIKU, reader_requests[(d, HAIKU)], results)
        sonnet = reader.collect(docket, SONNET, reader_requests[(d, SONNET)], results)
        merged, mixed = merge_docket(docket, sonnet, haiku)
        if args.all:
            sonnet_b = reader.collect(docket, SONNET, reader_requests[(d, SONNET_B)], results, label=SONNET_B)
        else:
            sonnet_b = reader.ReaderOutput()
        merged_sonnets, pair = merge_docket(docket, sonnet, sonnet_b)
        singles, single_dropped, single_failed = {}, 0, 0
        for label in variants:
            result = results.get(single_requests[(d, label)].key)
            singles[label], dropped = baselines.collect(docket, result, label, variants[label][2])
            single_dropped += dropped
            single_failed += int(result is None or not result.ok)
        every = {
            **singles,
            "haiku reader": [c for group in haiku.claims.values() for c in group],
            "sonnet reader": [c for group in sonnet.claims.values() for c in group],
            "sonnet reader B": [c for group in sonnet_b.claims.values() for c in group],
            "both readers": merged,
            "two sonnets": merged_sonnets,
        }
        claims[d] = {name: every[name] for name in CONFIGS}
        incomplete = [set(r.failed) | set(r.partial) for r in (haiku, sonnet, sonnet_b)]
        stats[d] = dict(comments=len(docket.comments),
                        failed=len(set().union(*incomplete)),
                        single_failed=single_failed,
                        shared=mixed["shared"], only_sonnet=mixed["only_primary"], only_haiku=mixed["only_secondary"],
                        stance_conflicts=mixed["stance_conflicts"], duplicates=mixed["duplicates"],
                        pair_shared=pair["shared"], pair_only_a=pair["only_primary"], pair_only_b=pair["only_secondary"],
                        pair_stance_conflicts=pair["stance_conflicts"], pair_duplicates=pair["duplicates"],
                        bad_ids=(haiku.dropped_sentence_ids + sonnet.dropped_sentence_ids
                                 + sonnet_b.dropped_sentence_ids + single_dropped))
        for name, group in claims[d].items():
            write_jsonl(out / d / f"{name.replace(' ', '_')}.jsonl", group)

    # ---- stage 2: judge every reference point against each source's own shortlist ----
    prepared = {d: judge.prepare(references[d], {n: c for n, c in claims[d].items() if n not in MERGED})
                for d in docket_ids}
    stage2 = [request for group in prepared.values() for request in judge.requests_of(group)]
    print(f"stage 2: {len(stage2)} judge calls, projected ${llm.projected_cost(stage2, batch=batch):.2f} ({args.mode})")
    judged = await run(llm, stage2, batch)

    rows = []
    print(f"\n{'docket':26} {'cmts':>4} {'ref':>4} " + " ".join(f"{SHORT[name]:>11}" for name in CONFIGS))
    for d in docket_ids:
        matches = judge.collect(prepared[d], judged)
        write_jsonl(out / d / "matches.jsonl", [m.__dict__ for m in matches])
        recalls = {name: judge.recall(matches, {c.claim_id for c in claims[d][name]}) for name in CONFIGS}
        row = dict(docket_id=d, reference_points=len(matches), **stats[d],
                   **{f"recall {name}": recalls[name] for name in CONFIGS},
                   **{f"claims {name}": len(claims[d][name]) for name in CONFIGS})
        rows.append(row)
        show = lambda value: "    n/a" if value is None else f"{100 * value:6.1f}%"  # noqa: E731
        print(f"{d:26} {stats[d]['comments']:>4} {len(matches):>4} " + " ".join(f"{show(recalls[n]):>11}" for n in CONFIGS))
    means = {}
    for name in CONFIGS:
        values = [r[f"recall {name}"] for r in rows if r[f"recall {name}"] is not None]
        means[name] = sum(values) / len(values) if values else None
    print(f"{'MEAN over dockets':26} {'':>4} {'':>4} "
          + " ".join(f"{('n/a' if means[n] is None else f'{100 * means[n]:.1f}%'):>11}" for n in CONFIGS))
    total_points = sum(r["reference_points"] for r in rows)
    pooled = {n: sum((r[f"recall {n}"] or 0) * r["reference_points"] for r in rows) / total_points for n in CONFIGS}
    print(f"{'POOLED over points':26} {'':>4} {total_points:>4} " + " ".join(f"{100 * pooled[n]:>10.1f}%" for n in CONFIGS))
    print(f"{'claims':26} {'':>4} {'':>4} "
          + " ".join(f"{sum(r[f'claims {n}'] for r in rows):>11}" for n in CONFIGS))
    groups = {name: [r for r in rows if group_of(r["comments"]) == name] for name in GROUPS}
    if sum(bool(members) for members in groups.values()) > 1:
        print("\nby docket size (pooled: over all reference points in the group; mean: average of the dockets' own recall):")
        print(f"  {'group':16} {'dockets':>7} {'points':>6} {'':6} " + " ".join(f"{SHORT[name]:>11}" for name in CONFIGS))
        for name, members in groups.items():
            points = sum(r["reference_points"] for r in members)
            if points:
                share = {n: sum((r[f"recall {n}"] or 0) * r["reference_points"] for r in members) / points for n in CONFIGS}
                mean = {n: sum(r[f"recall {n}"] or 0 for r in members) / len(members) for n in CONFIGS}
                print(f"  {size_label(name):16} {len(members):>7} {points:>6} {'pooled':6} "
                      + " ".join(f"{100 * share[n]:>10.1f}%" for n in CONFIGS))
                print(f"  {'':16} {'':>7} {'':>6} {'mean':6} " + " ".join(f"{100 * mean[n]:>10.1f}%" for n in CONFIGS))
    total = lambda key: sum(stats[d][key] for d in docket_ids)  # noqa: E731
    print("\nhow the two readers in each pair compare (claims in the merged set):")
    print(f"  {'pair':26} {'shared':>7} {'only 1st':>9} {'only 2nd':>9} {'support-vs-oppose':>18} {'same evidence, dropped':>23}")
    print(f"  {'sonnet + haiku':26} {total('shared'):>7} {total('only_sonnet'):>9} {total('only_haiku'):>9} "
          f"{total('stance_conflicts'):>18} {total('duplicates'):>23}")
    if args.all:
        print(f"  {'sonnet + sonnet B':26} {total('pair_shared'):>7} {total('pair_only_a'):>9} {total('pair_only_b'):>9} "
              f"{total('pair_stance_conflicts'):>18} {total('pair_duplicates'):>23}")
    problems = [(r["docket_id"], r["failed"], r["single_failed"]) for r in rows if r["failed"] or r["single_failed"]]
    if problems:
        print(f"\nfailed calls (docket, comments failed, single call failed): {problems}")

    with open(out / "recall.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nwrote {out}/recall.csv and per-docket claims and matches")
    print("\nspend so far:")
    for line in llm.store.summary():
        print(f"  {line['bucket']:12} {line['purpose']:12} {line['model']:18} {line['mode']:12} "
              f"calls={line['calls']:<5} in={line['input_tokens']:<9} out={line['output_tokens']:<8} ${line['cost_usd']:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
