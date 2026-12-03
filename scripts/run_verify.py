"""Run the verifier on claims that run_eval.py already produced, and show what it changes.

For each configuration it prints how many claims are supported by the sentences
they cite, right but mis-cited, overstated, or unsupported, and what recall is
left when the unsupported and overstated claims are removed. Recall alone rewards writing more claims. This is the check
on whether those claims hold up.

Nothing is re-read: claims and judgments are loaded from data/runs/<list>/.
Run scripts/run_eval.py on the same list first.

Usage, from the project root (needs ANTHROPIC_API_KEY):

    python scripts/run_verify.py --dockets configs/dockets/dev_small.txt
    python scripts/run_verify.py --dockets configs/dockets/dev_small.txt --models sonnet,haiku

With two models it also prints how often they agree. Add --dry-run to see the
projected cost without calling the API.

Opus is the verifier that agrees best with the hand labels (17 of 20, against
12 or 13 for Sonnet and Haiku), but it is too expensive to check every claim.
--sample checks a random sample with it instead:

    python scripts/run_verify.py --dockets configs/dockets/eval_mixed.txt --bucket evaluation --models opus --sample 100

takes 100 claims per configuration from each docket size group (small, medium,
large), for the single call and for both readers, and prints the share that
misreport the commenter, with a margin of error.
"""
import argparse
import asyncio
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.evaluation import judge  # noqa: E402
from pca.evaluation.sizes import GROUPS, group_of  # noqa: E402
from pca.evaluation.sizes import label as size_label  # noqa: E402
from pca.llm import HAIKU, LLM, OPUS, SONNET  # noqa: E402
from pca.schemas import Claim  # noqa: E402
from pca.steps import verifier  # noqa: E402
from pca.store import Store  # noqa: E402

# The evaluation stop was $20 for the reader stage. The Opus sample check adds a few dollars.
BUDGETS = {"development": 10.0, "evaluation": 23.0}
MODELS = {"sonnet": SONNET, "haiku": HAIKU, "opus": OPUS}
SAMPLED = ["single sonnet full", "both readers"]  # the Sonnet reader's claims are a subset of both readers'
READER_NAMES = {SONNET: "written by the Sonnet reader", HAIKU: "added by the Haiku reader"}
CONFIGS = ["single sonnet full", "sonnet reader", "both readers"]
LABELS = verifier.LABELS
SEED = 20261202


def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_run(folder: Path):
    """The claims of each configuration and the judgments, as run_eval.py wrote them."""
    missing = [name for name in [*CONFIGS, "matches"] if not (folder / f"{name.replace(' ', '_')}.jsonl").exists()]
    if missing:
        raise SystemExit(f"{folder} has no {missing}. Run scripts/run_eval.py on this list first.")
    claims = {name: [Claim(**row) for row in read_jsonl(folder / f"{name.replace(' ', '_')}.jsonl")] for name in CONFIGS}
    matches = [judge.Match(**row) for row in read_jsonl(folder / "matches.jsonl")]
    return claims, matches


def recalled(matches, claim_ids) -> int:
    return sum(1 for m in matches if m.judged and any(c in claim_ids for c in m.same))


def spotcheck(path: Path, dockets, claims_by_id, verdicts, rng, per_label=10):
    """A sample of verdicts with the quoted evidence, to read by eye."""
    lines = ["# Verifier spot check", "",
             "A random sample of verdicts. For each: the claim, the sentences it cites, and what the verifier said.", ""]
    for label in ["unsupported", "overstated", "citation", "supported"]:
        chosen = sorted(claim_id for claim_id, verdict in verdicts.items() if verdict.label == label)
        rng.shuffle(chosen)
        lines += [f"## {label} ({len(chosen)} in all, {min(per_label, len(chosen))} shown)", ""]
        for claim_id in chosen[:per_label]:
            claim, verdict = claims_by_id[claim_id], verdicts[claim_id]
            quote = dockets[claim.docket_id].comment(claim.comment_id).quote(claim.sentence_ids)
            lines += [f"**Claim** ({claim.found_by[0] if claim.found_by else claim.reader_model}, stance {claim.stance}): {claim.text}", "",
                      f"> {' '.join(quote.split())[:1200]}", "",
                      f"Verifier: {verdict.label}, stance {verdict.stance}. {verdict.reason}", "", "---", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def half_width(share: float, n: int) -> float:
    """95% margin of error for a share measured on a simple random sample of n."""
    return 1.96 * math.sqrt(share * (1 - share) / n) if n else 0.0


async def run_sample(args, llm, dockets, runs, docket_ids, base, name, batch):
    """Check a random sample of claims per configuration and size group, and report the shares with margins."""
    model = MODELS[name]
    rng = random.Random(SEED)
    group_dockets = {g: [d for d in docket_ids if group_of(len(dockets[d].comments)) == g] for g in GROUPS}
    pools, samples = {}, {}
    for config in SAMPLED:
        for group, members in group_dockets.items():
            pool = sorted((c for d in members for c in runs[d][0][config]), key=lambda c: c.claim_id)
            pools[(config, group)] = pool
            samples[(config, group)] = rng.sample(pool, min(args.sample, len(pool)))
    chosen = {d: [c for sample in samples.values() for c in sample if c.docket_id == d] for d in docket_ids}
    prepared = {d: verifier.build_requests(dockets[d], chosen[d], model) for d in docket_ids}
    requests = [request for d in docket_ids for request, _ in prepared[d]]
    total = sum(len(v) for v in chosen.values())
    print(f"{name}: a sample of {total} claims in {len(requests)} calls, projected ${llm.projected_cost(requests, batch=batch):.2f} "
          f"({args.mode}); the projection does not count thinking tokens, so expect more with Opus")
    print(f"bucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        return
    results = await (llm.run_batch(requests) if batch else llm.call_many(requests))
    verdicts, missing = {}, 0
    for d in docket_ids:
        output = verifier.collect(prepared[d], results)
        verdicts.update(output.verdicts)
        missing += len(output.missing)
        (base / d / f"verdicts_{name}_sample.jsonl").write_text(
            "".join(v.model_dump_json() + "\n" for v in output.verdicts.values()), encoding="utf-8")

    flagged = lambda claim: verdicts[claim.claim_id].label in ("overstated", "unsupported")  # noqa: E731
    print(f"\nverifier: {name}, on a random sample of up to {args.sample} claims per configuration and size group "
          f"(seed {SEED}; {missing} claims got no verdict)")
    print(f"  {'configuration':20} {'group':16} {'claims':>7} {'sampled':>8} {'supported':>10} {'citation':>9} {'overstated':>11} "
          f"{'unsupported':>12} | {'misreports the commenter':>26}")
    for config in SAMPLED:
        weighted, variance, weight_total = 0.0, 0.0, 0
        for group in GROUPS:
            judged = [c for c in samples[(config, group)] if c.claim_id in verdicts]
            if not judged:
                continue
            counts = Counter(verdicts[c.claim_id].label for c in judged)
            share = (counts["overstated"] + counts["unsupported"]) / len(judged)
            weight = len(pools[(config, group)])
            weighted, weight_total = weighted + weight * share, weight_total + weight
            variance += (weight ** 2) * share * (1 - share) / len(judged)
            print(f"  {config:20} {size_label(group):16} {weight:>7} {len(judged):>8} "
                  + " ".join(f"{100 * counts[label] / len(judged):>{w}.1f}%" for label, w in zip(LABELS, (9, 8, 10, 11)))
                  + f" | {100 * share:>17.1f}% +/- {100 * half_width(share, len(judged)):.1f}")
        if weight_total:
            overall = weighted / weight_total
            print(f"  {config:20} {'all, by claims':16} {weight_total:>7} {'':>8} {'':>10} {'':>9} {'':>11} {'':>12} | "
                  f"{100 * overall:>17.1f}% +/- {100 * 1.96 * math.sqrt(variance) / weight_total:.1f}")
    merged = [c for group in GROUPS for c in samples[("both readers", group)] if c.claim_id in verdicts]
    for model_id, description in READER_NAMES.items():
        part = [c for c in merged if c.claim_id.split("::")[1] == model_id]
        if part:
            share = sum(flagged(c) for c in part) / len(part)
            print(f"  both readers, {description}: {len(part)} sampled, {100 * share:.1f}% +/- {100 * half_width(share, len(part)):.1f} misreport")
    for label, test in (("found by both readers", lambda c: len(c.found_by) > 1), ("found by one reader only", lambda c: len(c.found_by) == 1)):
        part = [c for c in merged if test(c)]
        if part:
            share = sum(flagged(c) for c in part) / len(part)
            print(f"  both readers, {label}: {len(part)} sampled, {100 * share:.1f}% +/- {100 * half_width(share, len(part)):.1f} misreport")
    claims_by_id = {c.claim_id: c for sample in samples.values() for c in sample}
    spotcheck(base / f"verifier_spotcheck_{name}_sample.md", dockets, claims_by_id, verdicts, random.Random(SEED), per_label=40)
    print(f"  wrote {base}/verifier_spotcheck_{name}_sample.md (every flagged claim up to 40 per label, with its quoted sentences)")
    print("\nspend so far:")
    for line in llm.store.summary():
        print(f"  {line['bucket']:12} {line['purpose']:12} {line['model']:18} {line['mode']:12} "
              f"calls={line['calls']:<5} in={line['input_tokens']:<9} out={line['output_tokens']:<8} ${line['cost_usd']:.4f}")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dockets", required=True, help="file with one docket ID per line")
    parser.add_argument("--models", default="sonnet", help="verifier models, comma separated: sonnet, haiku, opus")
    parser.add_argument("--sample", type=int, default=0,
                        help="check only this many random claims per configuration and size group (one model)")
    parser.add_argument("--mode", choices=["live", "batch"], default="batch")
    parser.add_argument("--bucket", choices=sorted(BUDGETS), default="development")
    parser.add_argument("--runs", default="data/runs")
    parser.add_argument("--cache", default=".cache/pca.db")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    batch = args.mode == "batch"
    names = [name.strip() for name in args.models.split(",") if name.strip()]
    if not names or any(name not in MODELS for name in names):
        raise SystemExit(f"--models takes any of {sorted(MODELS)}, comma separated")

    docket_ids = Path(args.dockets).read_text().split()
    base = Path(args.runs) / Path(args.dockets).stem
    llm = LLM(Store(args.cache), bucket=args.bucket, budget_usd=BUDGETS[args.bucket])
    dockets = {d: load_labelled_docket(d) for d in docket_ids}
    runs = {d: load_run(base / d) for d in docket_ids}
    if args.sample:
        if len(names) != 1:
            raise SystemExit("--sample takes one model")
        await run_sample(args, llm, dockets, runs, docket_ids, base, names[0], batch)
        return

    # every claim once, whichever configurations it appears in
    to_check = {d: list({c.claim_id: c for name in CONFIGS for c in runs[d][0][name]}.values()) for d in docket_ids}
    prepared = {(d, name): verifier.build_requests(dockets[d], to_check[d], MODELS[name])
                for d in docket_ids for name in names}
    for name in names:
        requests = [request for d in docket_ids for request, _ in prepared[(d, name)]]
        print(f"{name}: {sum(len(v) for v in to_check.values())} claims in {len(requests)} calls, "
              f"projected ${llm.projected_cost(requests, batch=batch):.2f} ({args.mode})")
    print(f"bucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        return
    everything = [request for group in prepared.values() for request, _ in group]
    results = await (llm.run_batch(everything) if batch else llm.call_many(everything))

    claims_by_id = {c.claim_id: c for d in docket_ids for c in to_check[d]}
    all_verdicts = {}
    for name in names:
        verdicts, missing = {}, 0
        for d in docket_ids:
            output = verifier.collect(prepared[(d, name)], results)
            verdicts.update(output.verdicts)
            missing += len(output.missing)
            (base / d / f"verdicts_{name}.jsonl").write_text(
                "".join(v.model_dump_json() + "\n" for v in output.verdicts.values()), encoding="utf-8")
        all_verdicts[name] = verdicts
        points = sum(1 for d in docket_ids for m in runs[d][1] if m.judged)

        print(f"\nverifier: {name}   ({missing} claims got no verdict)")
        print(f"  {'configuration':20} {'claims':>6} {'supported':>10} {'citation':>9} {'overstated':>11} {'unsupported':>12} "
              f"{'stance differs':>15} | {'recall':>7} {'minus unsupported':>18} {'and overstated':>15}")
        for config in CONFIGS:
            group = [c for d in docket_ids for c in runs[d][0][config]]
            counts = Counter(verdicts[c.claim_id].label for c in group if c.claim_id in verdicts)
            judged = sum(counts.values()) or 1
            differs = sum(1 for c in group if c.claim_id in verdicts and verdicts[c.claim_id].stance != c.stance)
            hits = {"all": 0, "minus": 0, "only": 0}
            for d in docket_ids:
                ids = {c.claim_id for c in runs[d][0][config]}
                label_of = lambda claim_id: verdicts[claim_id].label if claim_id in verdicts else None  # noqa: E731
                hits["all"] += recalled(runs[d][1], ids)
                hits["minus"] += recalled(runs[d][1], {i for i in ids if label_of(i) != "unsupported"})
                hits["only"] += recalled(runs[d][1], {i for i in ids if label_of(i) not in ("unsupported", "overstated")})
            print(f"  {config:20} {len(group):>6} " + " ".join(f"{100 * counts[label] / judged:>{w}.1f}%" for label, w in zip(LABELS, (9, 8, 10, 11)))
                  + f" {100 * differs / judged:>14.1f}% | " + f"{100 * hits['all'] / points:>6.1f}% {100 * hits['minus'] / points:>17.1f}% "
                  f"{100 * hits['only'] / points:>14.1f}%")
        spotcheck(base / f"verifier_spotcheck_{name}.md", dockets, claims_by_id, verdicts, random.Random(SEED))
        print(f"  wrote {base}/verifier_spotcheck_{name}.md")

    if len(names) == 2:
        first, second = (all_verdicts[name] for name in names)
        shared = sorted(set(first) & set(second))
        table = Counter((first[i].label, second[i].label) for i in shared)
        agree = sum(table[(label, label)] for label in LABELS)
        print(f"\nagreement between {names[0]} (rows) and {names[1]} (columns) on {len(shared)} claims: "
              f"{100 * agree / max(len(shared), 1):.1f}%")
        flagged = lambda v: v.label in ("overstated", "unsupported")  # noqa: E731
        same_flag = sum(1 for i in shared if flagged(first[i]) == flagged(second[i]))
        print(f"  agreement on the question that matters (overstated or unsupported, against the rest): "
              f"{100 * same_flag / max(len(shared), 1):.1f}%")
        print(f"  {'':12} " + " ".join(f"{label:>12}" for label in LABELS))
        for row in LABELS:
            print(f"  {row:12} " + " ".join(f"{table[(row, column)]:>12}" for column in LABELS))

    print("\nspend so far:")
    for line in llm.store.summary():
        print(f"  {line['bucket']:12} {line['purpose']:12} {line['model']:18} {line['mode']:12} "
              f"calls={line['calls']:<5} in={line['input_tokens']:<9} out={line['output_tokens']:<8} ${line['cost_usd']:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
