"""Run the whole pipeline on one or more dockets: read, cluster, write the report.

Steps, in order:

1. Fetch the docket from the Mirrulations mirror if it is not on disk yet, and decide what to read
   (pca/steps/sampling.py). A docket that would cost more than $3 to read in full at batch prices is
   sampled: comments with attachments and one copy of each form letter are read by both readers, long
   typed comments by Haiku, and a random 1,000 short typed comments by Haiku. Counts resting on the
   sample are shown as estimates. Everything else is read in full by both readers.
2. Read with both readers (Haiku and Sonnet) and merge their claims.
3. If the docket has a final rule: list the points the agency says commenters made (Reference A)
   and match them to the readers' claims. This is what the report's agency section is built from.
   Skipped with --open, or when there is no final rule.
4. Group the claims into points and arguments (scripts/run_cluster.py).
5. Write the report (scripts/run_report.py): an open-rule report, or a finished-rule report with
   what the agency answered.

Every call is cached, so a rerun costs nothing unless a prompt or the text changed.

Usage, from the project root (needs ANTHROPIC_API_KEY):

    python scripts/run_docket.py EPA-R05-OAR-2021-0536 --mode live
    python scripts/run_docket.py APHIS-2020-0101 FAA-2017-0782 --name featured --bucket featured
    python scripts/run_docket.py EPA-R05-OAR-2021-0536 --open --mode live

Writes everything to data/runs/<name>/<docket>/ (name defaults to "pipeline"): the readers' claims,
commenters.json, matches.jsonl for a finished rule, arguments.jsonl and arguments.md, and the report files
(report_selective.md, report_arguments.md, and report_agency.md for a finished rule).

Add --dry-run to see the projected cost of reading (and of the agency steps) without calling the API.
Clustering and the report are projected by their own scripts once the claims exist.
"""
import argparse
import asyncio
import importlib.util
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pca.budgets import BUDGETS  # noqa: E402
from pca.data.assemble import MIRROR, load_labelled_docket  # noqa: E402
from pca.data.mirrulations import MirrulationsStore  # noqa: E402
from pca.evaluation import judge  # noqa: E402
from pca.evaluation import reference as agency_points  # noqa: E402
from pca.llm import HAIKU, LLM, SONNET  # noqa: E402
from pca.steps import cluster, reader, sampling  # noqa: E402
from pca.steps.merge import merge_claims  # noqa: E402
from pca.store import Store  # noqa: E402

READERS = {"haiku reader": HAIKU, "sonnet reader": SONNET}
EVALUATION_LISTS = {p.stem for p in (ROOT / "configs" / "dockets").glob("*.txt")}


def load_script(name):
    """Import scripts/<name>.py as a module, to call its main() with arguments."""
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write((record.model_dump_json() if hasattr(record, "model_dump_json") else json.dumps(record)) + "\n")


def merge_docket(docket, primary, secondary):
    """Merge the two readers comment by comment: every Sonnet claim, plus Haiku claims on other sentences."""
    merged = []
    for comment in docket.comments:
        merged.extend(merge_claims(primary.claims.get(comment.comment_id, []),
                                   secondary.claims.get(comment.comment_id, [])).claims)
    return merged


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dockets", nargs="+", help="one or more docket IDs")
    parser.add_argument("--name", default="pipeline", help="folder under data/runs/ for the results")
    parser.add_argument("--open", action="store_true", help="treat every rule as open: no agency steps, no agency section")
    parser.add_argument("--mode", choices=["live", "batch"], default="batch",
                        help="batch costs half as much and can take minutes to hours; live answers at once")
    parser.add_argument("--bucket", choices=sorted(BUDGETS), default="development")
    parser.add_argument("--cache", default=".cache/pca.db")
    parser.add_argument("--runs", default="data/runs", help="where the results go, under <runs>/<name>/")
    parser.add_argument("--reference", default="data/reference", help="where the agency's points of finished rules go")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--threshold", type=float, default=sampling.THRESHOLD_USD,
                        help="sample a docket whose full reading would cost more than this, in dollars at batch prices")
    parser.add_argument("--sample", type=int, default=sampling.SAMPLE_SIZE, help="short typed comments read in a sampled docket")
    parser.add_argument("--force-sample", action="store_true", help="sample even under the threshold, to test sampling")
    parser.add_argument("--strata", type=int, default=0,
                        help="in a sampled docket, spread each sample over this many groups of similar comments, grouped by "
                             "embedding with --embed-model (entry 39: Gemma with 10 groups made the largest counts about a "
                             "third more precise). 0, the default: a simple random sample, no embeddings needed")
    parser.add_argument("--long-sample", type=int, default=None,
                        help="in a sampled docket, read only a random this many long typed comments (default: all of them)")
    parser.add_argument("--topic-size", type=int, default=cluster.TOPIC_SIZE, help="passed to run_cluster.py")
    parser.add_argument("--limit", type=int, default=0,
                        help="for tests: read only a random this many of the comments the plan reads. Use with --no-report")
    parser.add_argument("--no-report", action="store_true", help="stop after clustering")
    parser.add_argument("--recluster", action="store_true",
                        help="cluster again even when arguments from the same claims and settings exist")
    parser.add_argument("--effort", choices=["default", "low"], default="default", help="passed to run_cluster.py")
    parser.add_argument("--assign-model", choices=["sonnet", "haiku"], default="sonnet", help="passed to run_cluster.py")
    parser.add_argument("--max-topics", type=int, default=25, help="passed to run_cluster.py")
    parser.add_argument("--piles", choices=["topics", "embed"], default="topics",
                        help="how a docket over 1,100 claims is split before clustering; passed to run_cluster.py")
    parser.add_argument("--embed-model", default="minilm",
                        help="the embedding model for --strata and --piles embed: minilm, gemma or harrier (pca/embed.py)")
    args = parser.parse_args()
    if args.name in EVALUATION_LISTS:
        raise SystemExit(f"'{args.name}' is an evaluation list in configs/dockets/. Its folder holds evaluation results "
                         "that this command would overwrite. Choose another --name.")
    batch = args.mode == "batch"
    docket_ids = list(dict.fromkeys(args.dockets))
    runs = Path(args.runs)
    base = runs / args.name
    lists = runs / "_lists"
    lists.mkdir(parents=True, exist_ok=True)
    docket_list = lists / f"{args.name}.txt"
    docket_list.write_text("\n".join(docket_ids) + "\n", encoding="utf-8")

    async def run(llm, requests, label):
        requests = list(requests)
        if not requests:
            return {}
        print(f"{label}: {len(requests)} calls, projected ${llm.projected_cost(requests, batch=batch):.2f} ({args.mode})")
        return await (llm.run_batch(requests) if batch else llm.call_many(requests))

    # ---- step 1: the text ----
    mirror = MirrulationsStore(MIRROR)
    for d in docket_ids:
        if not mirror.has_docket(d):
            print(f"{d}: not on disk, fetching it from the Mirrulations mirror")
            print(f"{d}: {mirror.fetch_docket(d)} files fetched")
    dockets = {d: load_labelled_docket(d) for d in docket_ids}
    finished = {d for d, docket in dockets.items() if not args.open and agency_points.eligible_rules(docket)}
    plans = {}
    embedder = None
    if args.strata:
        from pca.embed import Embedder
        embedder = Embedder(args.embed_model)  # loaded only if a docket is sampled; vectors are cached
    for d, docket in dockets.items():
        state = "finished rule" if d in finished else ("open rule (--open)" if args.open else "open rule (no final rule found)")
        print(f"{d}: {len(docket.comments)} comments, {len(docket.unreadable_comments)} unreadable; {state}")
        plans[d] = sampling.make_plan(docket, args.threshold, args.sample, args.force_sample, long_sample=args.long_sample,
                                      strata=args.strata, embedder=embedder)
        plan = plans[d]
        if args.limit and args.limit < len(plan.read):
            keep = set(random.Random(f"{d}/limit{args.limit}").sample(plan.read, args.limit))
            plan.read = [i for i in plan.read if i in keep]
            plan.sonnet = [i for i in plan.sonnet if i in keep]
            print(f"   --limit: reading {len(plan.read):,} of them, {len(plan.sonnet):,} by both readers")
        if plan.sampled:
            print(f"   reading all of it would cost about ${plan.projected_usd:.2f} (batch), over ${args.threshold:.2f}: sampling")
            for part, (total, read) in plan.parts.items():
                print(f"   {part:13} {total:7,} comments, {read:6,} read")
        else:
            print(f"   reading all of it: about ${plan.projected_usd:.2f} (batch), read in full")
        if not args.dry_run:
            (base / d).mkdir(parents=True, exist_ok=True)
            plan.save(base / d / "plan.json")

    llm = LLM(Store(args.cache), bucket=args.bucket, budget_usd=BUDGETS[args.bucket])

    # ---- step 2: both readers ----
    to_read = {d: {HAIKU: sampling.subset(docket, plans[d].read), SONNET: sampling.subset(docket, plans[d].sonnet)}
               for d, docket in dockets.items()}
    reader_requests = {(d, model): reader.build_requests(to_read[d][model], model)
                       for d in dockets for model in READERS.values()}
    reading = [r for group in reader_requests.values() for r in reader.flatten(group)]
    reference_requests = {d: agency_points.build_requests(dockets[d]) for d in finished}
    listing = [entry.request for entries in reference_requests.values() for entry in entries]
    print(f"\nbucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        print(f"read: {len(reading)} calls, projected ${llm.projected_cost(reading, batch=batch):.2f} ({args.mode})")
        if listing:
            print(f"agency points: {len(listing)} calls, projected ${llm.projected_cost(listing, batch=batch):.2f} ({args.mode}); "
                  "matching them to the claims is projected once the claims exist")
        print("clustering and the report are projected once the claims exist")
        return
    results = await run(llm, reading + listing, "step 2, read" + (" and list the agency's points" if listing else ""))

    claims = {}
    for d, full in dockets.items():
        docket = to_read[d][HAIKU]  # every comment read; the Sonnet reader read some or all of them
        outputs = {name: reader.collect(docket, model, reader_requests[(d, model)], results) for name, model in READERS.items()}
        haiku, sonnet = outputs["haiku reader"], outputs["sonnet reader"]
        claims[d] = {
            "haiku reader": [c for group in haiku.claims.values() for c in group],
            "sonnet reader": [c for group in sonnet.claims.values() for c in group],
            "both readers": merge_docket(docket, sonnet, haiku),
        }
        for name, group in claims[d].items():
            write_jsonl(base / d / f"{name.replace(' ', '_')}.jsonl", group)
        # the kind of commenter as the readers judged it; used where DOCKET has no label
        groups = {**haiku.groups, **sonnet.groups}
        (base / d / "commenters.json").write_text(json.dumps(groups, indent=1), encoding="utf-8")
        failed = set(haiku.failed) | set(sonnet.failed) | set(haiku.partial) | set(sonnet.partial)
        print(f"{d}: {len(claims[d]['both readers'])} claims from {len(docket.comments)} comments"
              + (f"; {len(failed)} comments not fully read" if failed else ""))

    # ---- step 3: for a finished rule, the agency's points and which claims make them ----
    if finished:
        references = {}
        for d in finished:
            points, failed = agency_points.assemble(dockets[d], reference_requests[d], results)
            write_jsonl(Path(args.reference) / f"{d}.jsonl", points)
            references[d] = agency_points.scored(points)
            print(f"{d}: the final rule describes {len(references[d])} points from public comments"
                  + (f" ({failed} parts of the rule could not be read)" if failed else ""))
        prepared = {d: judge.prepare(references[d], {n: claims[d][n] for n in READERS}) for d in finished}
        judged = await run(llm, (r for group in prepared.values() for r in judge.requests_of(group)),
                           "step 3, match the agency's points to the claims")
        for d in finished:
            write_jsonl(base / d / "matches.jsonl", [m.__dict__ for m in judge.collect(prepared[d], judged)])

    # ---- steps 4 and 5: clustering and the report ----
    common = ["--dockets", str(docket_list), "--mode", args.mode, "--bucket", args.bucket, "--runs", str(runs), "--cache", args.cache]
    report_flags = ["--reference", args.reference]
    print("\n---- step 4, group the claims into points and arguments ----")
    clusterer = load_script("run_cluster")
    cluster_argv = common + ["--effort", args.effort, "--assign-model", args.assign_model,
                             "--max-topics", str(args.max_topics), "--topic-size", str(args.topic_size),
                             "--piles", args.piles, "--embed-model", args.embed_model]
    wanted = clusterer.settings(clusterer.build_parser().parse_args(cluster_argv))
    # arguments built from the same claims with the same settings, and with no failed calls, are reused: a second
    # report for the same docket (for example --open) then refers to exactly the same arguments as the first
    to_cluster = []
    for d in docket_ids:
        meta = base / d / "arguments.meta.json"
        reuse = False
        if meta.exists() and not args.recluster:
            saved = json.loads(meta.read_text(encoding="utf-8"))
            reuse = (saved.get("complete") and saved.get("settings") == wanted
                     and saved.get("claims_sha256") == clusterer.claims_digest(base / d / "both_readers.jsonl"))
        if reuse:
            print(f"{d}: reusing its arguments (same claims and settings; --recluster to cluster again)")
        else:
            to_cluster.append(d)
    if to_cluster:
        docket_list.write_text("\n".join(to_cluster) + "\n", encoding="utf-8")
        await clusterer.main(cluster_argv)
        docket_list.write_text("\n".join(docket_ids) + "\n", encoding="utf-8")
    if args.no_report:
        print(f"\nstopped after clustering (--no-report). Results are in {base}/<docket>/")
        return
    print("\n---- step 5, write the report ----")
    report = load_script("run_report")
    open_ones = [d for d in docket_ids if d not in finished]
    if finished and open_ones:
        # one report call per kind, so each gets the right flag
        for group, flags in ((sorted(finished), []), (open_ones, ["--no-agency"])):
            part = lists / f"{args.name}.txt"
            part.write_text("\n".join(group) + "\n", encoding="utf-8")
            await report.main(common + report_flags + flags)
        docket_list.write_text("\n".join(docket_ids) + "\n", encoding="utf-8")
    else:
        await report.main(common + report_flags + (["--no-agency"] if open_ones else []))

    print(f"\ndone. Results are in {base}/<docket>/:")
    for d in docket_ids:
        name = "report_selective.md" if d in finished else "report_selective_open.md"
        print(f"  {d}: {base / d / name}" + (f", {base / d / 'report_agency.md'}" if d in finished else ""))


if __name__ == "__main__":
    asyncio.run(main())
