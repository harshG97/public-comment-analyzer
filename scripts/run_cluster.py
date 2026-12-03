"""Cluster the claims that run_eval.py produced into arguments, and show how well it worked.

Up to six rounds. Dockets with more than 1,100 claims are first split into topics
(list the topics, then assign every claim to one), or with --piles embed into piles
by embedding (k-means on the claims, then a short name for each pile). Then, inside each topic or
each small docket, the specific points are listed, every claim is assigned to
a point, and the points are grouped into arguments. For a docket that was
split, a last round joins arguments that take the same position in different
topics.

Nothing is re-read: claims and judgments are loaded from data/runs/<list>/.
Run scripts/run_eval.py on the same list first.

Usage, from the project root (needs ANTHROPIC_API_KEY):

    python scripts/run_cluster.py --dockets configs/dockets/dev_small.txt
    python scripts/run_cluster.py --dockets configs/dockets/dev_small.txt --assign-model haiku --tag haiku

Writes arguments.jsonl and a readable arguments.md per docket (with --tag, arguments_<tag>.*).
Add --dry-run to see a rough cost without calling the API.
"""
import argparse
import asyncio
import hashlib
import json
from collections import Counter
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.assemble import fill_commenter_groups, load_labelled_docket  # noqa: E402
from pca.evaluation import judge  # noqa: E402
from pca.evaluation.grouping import pair_agreement  # noqa: E402
from pca.budgets import BUDGETS  # noqa: E402
from pca.llm import HAIKU, LLM, MEASURED_CHARS_PER_TOKEN, SONNET  # noqa: E402
from pca.schemas import Claim  # noqa: E402
from pca.steps import cluster  # noqa: E402
from pca.steps.verifier import rule_name  # noqa: E402
from pca.store import Store  # noqa: E402

MODELS = {"sonnet": SONNET, "haiku": HAIKU}


def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def claims_digest(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def settings(args) -> dict:
    """The clustering settings that change the result. Two runs with the same claims and settings can share arguments.
    The pile settings are recorded only for piles by embedding, so arguments made before that option still match."""
    chosen = {k: getattr(args, k) for k in ("config", "assign_model", "effort", "max_topics", "topic_size", "split_above",
                                             "induce_sample", "join_max")}
    if getattr(args, "piles", "topics") == "embed":
        chosen.update(piles="embed", embed_model=args.embed_model)
    return chosen


def render(docket, arguments, claims_by_id) -> str:
    """A readable list of a docket's arguments, most widely made first, with the points made for each."""
    grouped = [a for a in arguments if not a.unclustered]
    singles = [a for a in arguments if a.unclustered]
    lines = [f"# {docket.title or docket.docket_id}", "",
             f"{len(claims_by_id)} claims from {len(docket.comments)} comments, grouped into {len(grouped)} arguments "
             f"made up of {sum(len(a.points) for a in grouped)} points. {len(singles)} claims fitted no point and are listed at the end.", ""]
    for topic in [None]:
        for argument in sorted(grouped, key=lambda a: -len(a.comment_ids)):
            who = ", ".join(f"{n} {group}" for group, n in sorted(argument.counts_by_group.items(), key=lambda item: -item[1]))
            lines += [f"### {argument.title}", "", argument.text, "",
                      f"*{argument.stance}; {len(argument.comment_ids)} comments ({who}); {len(argument.claim_ids)} claims; "
                      f"claim stances {argument.stance_counts}*", ""]
            for point in argument.points:
                example = claims_by_id[point.claim_ids[0]]
                where = f" [{point.topic}]" if point.topic else ""
                lines.append(f"- **{point.title}** ({len(point.comment_ids)} comments){where}. {point.text}")
                lines.append(f"  - e.g. \"{example.text}\" ({example.comment_id})")
            lines.append("")
    if singles:
        lines += ["## Not grouped", ""] + [f"- {a.text} ({claims_by_id[a.claim_ids[0]].comment_id})" for a in singles] + [""]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dockets", required=True, help="file with one docket ID per line")
    parser.add_argument("--config", default="both readers", help="which configuration's claims to cluster")
    parser.add_argument("--assign-model", choices=sorted(MODELS), default="sonnet",
                        help="model that assigns claims to points. Haiku is cheaper but placed claims loosely on the dev set. "
                             "Claims are always assigned to topics by Haiku")
    parser.add_argument("--tag", default="", help="suffix for the output files, to keep two runs side by side")
    parser.add_argument("--effort", choices=["default", "low"], default="default",
                        help="effort for listing topics and points and for grouping (rounds 1, 3, 5, 6). Low is cheaper, "
                             "for very large dockets")
    parser.add_argument("--max-topics", type=int, default=cluster.MAX_TOPICS,
                        help="most topics a large docket is split into; more topics keep each pile near 150 claims")
    parser.add_argument("--topic-size", type=int, default=cluster.TOPIC_SIZE,
                        help="claims per topic to aim for when a docket is split. Larger piles mean fewer, larger listing calls")
    parser.add_argument("--piles", choices=["topics", "embed"], default="topics",
                        help="how a large docket is split: topics listed by a model and assigned by Haiku (rounds 1 and 2), "
                             "or piles by embedding, named by Haiku (needs .[embed])")
    parser.add_argument("--embed-model", default="minilm", help="with --piles embed: minilm, gemma or harrier (pca/embed.py)")
    parser.add_argument("--split-above", type=int, default=cluster.SPLIT_ABOVE,
                        help="split a docket into topics only when it has more claims than this")
    parser.add_argument("--induce-sample", type=int, default=cluster.INDUCE_SAMPLE,
                        help="most claims shown when listing topics or points; a larger pile is sampled")
    parser.add_argument("--join-max", type=int, default=cluster.JOIN_MAX,
                        help="most arguments joined in one call of round 6; more are joined in steps")
    parser.add_argument("--mode", choices=["live", "batch"], default="batch")
    parser.add_argument("--bucket", choices=sorted(BUDGETS), default="development")
    parser.add_argument("--runs", default="data/runs")
    parser.add_argument("--cache", default=".cache/pca.db")
    parser.add_argument("--dry-run", action="store_true")
    return parser


async def main(argv: list[str] | None = None):
    parser = build_parser()
    args = parser.parse_args(argv)
    batch = args.mode == "batch"
    assign_model = MODELS[args.assign_model]
    defaults = args.effort == "default"  # False: Sonnet at low effort, as the readers run

    docket_ids = Path(args.dockets).read_text().split()
    base = Path(args.runs) / Path(args.dockets).stem
    name = args.config.replace(" ", "_")
    llm = LLM(Store(args.cache), bucket=args.bucket, budget_usd=BUDGETS[args.bucket])
    dockets = {d: load_labelled_docket(d) for d in docket_ids}
    for d in docket_ids:
        fill_commenter_groups(dockets[d], base / d / "commenters.json")  # only for dockets DOCKET has no labels for
    claims = {}
    for d in docket_ids:
        path = base / d / f"{name}.jsonl"
        if not path.exists():
            raise SystemExit(f"{path} is missing. Run scripts/run_eval.py on this list first.")
        claims[d] = [Claim(**row) for row in read_jsonl(path)]
    rules = {d: rule_name(dockets[d]) for d in docket_ids}

    failures = []  # (label, purpose) of calls that failed even after a retry

    async def run(requests, label, record=True):
        """record=False: the caller deals with failed calls itself and reports what is still missing."""
        requests = list(requests)
        if requests:
            print(f"{label}: {len(requests)} calls, projected ${llm.projected_cost(requests, batch=batch):.2f} ({args.mode})")
        results, failed = await llm.run_all(requests, batch)
        if record:
            failures.extend((label, r.purpose) for r in failed)
        return results

    big = [d for d in docket_ids if len(claims[d]) > args.split_above]
    total_tokens = sum(len(c.text) for d in docket_ids for c in claims[d]) / MEASURED_CHARS_PER_TOKEN
    rough = (1.5 * total_tokens * 1.0 + 0.5 * total_tokens * 5.0) / 1e6           # listing and grouping on Sonnet, with output
    rough += (1.6 * total_tokens * (1.0 if assign_model == SONNET else 0.05)) / 1e6 * 1.6  # assigning claims to points
    rough += (1.2 * total_tokens * 0.05) / 1e6 * (len(big) / max(len(docket_ids), 1))       # assigning claims to topics
    rough *= 1 if batch else 2
    print(f"{sum(len(v) for v in claims.values())} claims in {len(docket_ids)} dockets; {len(big)} dockets are split into topics first. "
          f"Rough total cost ${rough:.2f} ({args.mode}); bucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        return

    # ---- rounds 1 and 2: topics, for the big dockets ----
    buckets = {d: {"": claims[d]} for d in docket_ids}  # a small docket, or a failed topic list: one pile
    if args.piles == "embed":
        # piles by embedding instead: same number of piles as topics would be asked for, each named by Haiku
        from pca.embed import Embedder
        embedder = Embedder(args.embed_model)
        cut = {d: cluster.embedding_piles(claims[d], cluster.topics_wanted(len(claims[d]), args.max_topics, args.topic_size),
                                          d, embedder) for d in big}
        naming = {(d, i): cluster.name_request(pile, rules[d]) for d in big for i, pile in enumerate(cut[d])}
        results = await run(naming.values(), f"piles by embedding ({args.embed_model}), name them")
        for d in big:
            buckets[d] = {}
            for i, pile in enumerate(cut[d]):
                title = cluster.parse_name(results.get(naming[(d, i)].key), f"Pile {i + 1}")
                buckets[d][title if title not in buckets[d] else f"{title} ({i + 1})"] = pile
    else:
        topic_requests = {d: cluster.induce_request(claims[d], "topics", rules[d], model_defaults=defaults,
                                                    max_topics=args.max_topics, sample_size=args.induce_sample,
                                                    topic_size=args.topic_size) for d in big}
        results = await run(topic_requests.values(), "round 1, list topics")
        topics = {d: cluster.parse_groups(results.get(topic_requests[d].key), "topics") for d in big}
        prepared = {d: cluster.assign_requests(claims[d], topics[d], "topics", rules[d], HAIKU) for d in big}
        results = await run((r for d in big for r, _ in prepared[d]), "round 2, assign claims to topics")
        for d in big:
            if topics[d]:
                placed = cluster.collect_assignments(prepared[d], results, len(topics[d]))
                buckets[d] = cluster.split_by_topic(claims[d], topics[d], placed)

    # ---- rounds 3 and 4: the points in every pile, and which point each claim makes ----
    piles = {(d, topic): pile for d in docket_ids for topic, pile in buckets[d].items() if pile}
    induce = {key: cluster.induce_request(pile, "points", rules[key[0]], model_defaults=defaults, sample_size=args.induce_sample)
              for key, pile in piles.items()}
    results = await run(induce.values(), "round 3, list points", record=False)
    listed = {key: cluster.parse_groups(results.get(request.key), "points") for key, request in induce.items()}
    # a pile whose points could not be listed, usually because the list ran past the output limit: list each half of
    # it instead, and each quarter of a half that fails too. The points of the parts are listed together for round 4
    missing = {key: [piles[key]] for key in piles if not listed[key]}
    for depth in range(1, cluster.LIST_SPLITS + 1):
        parts, too_small = [], {}
        for key, chunks in missing.items():
            for chunk in chunks:
                if len(chunk) >= cluster.LIST_SPLIT_MIN:
                    parts += [(key, half) for half in cluster.halves(chunk)]
                else:
                    too_small.setdefault(key, []).append(chunk)  # stays missing
        if not parts:
            break
        again = [cluster.induce_request(half, "points", rules[key[0]], model_defaults=defaults, sample_size=args.induce_sample)
                 for key, half in parts]
        results = await run(again, f"round 3, list points of {len(parts)} parts of piles that failed", record=False)
        missing = too_small
        for (key, half), request in zip(parts, again):
            groups = cluster.parse_groups(results.get(request.key), "points")
            if groups:
                listed[key] = listed[key] + groups
            else:
                missing.setdefault(key, []).append(half)
    unlisted = sum(len(chunks) for chunks in missing.values())
    failures.extend(("round 3, list points", "cluster_points") for _ in range(unlisted))
    prepared = {key: cluster.assign_requests(pile, listed[key], "points", rules[key[0]], assign_model) for key, pile in piles.items()}
    results = await run((r for pairs in prepared.values() for r, _ in pairs), "round 4, assign claims to points")
    points, unplaced = {}, {}
    for key, pile in piles.items():
        placed = cluster.collect_assignments(prepared[key], results, len(listed[key]))
        points[key], unplaced[key] = cluster.build_points(pile, listed[key], placed, key[1])

    # ---- round 5: group the points into arguments ----
    merges = {key: cluster.merge_request(points[key], rules[key[0]], model_defaults=defaults) for key in piles}
    results = await run((r for r in merges.values() if r), "round 5, group points into arguments")
    merged = {key: cluster.parse_merge(results.get(request.key) if request else None, len(points[key]))
              for key, request in merges.items()}

    # ---- round 6: for dockets that were split, join arguments that take the same position in different topics ----
    built = {}
    for d in docket_ids:
        commenter = {c.comment_id: (c.commenter_group or "other") for c in dockets[d].comments}
        built[d] = []
        for slot, (topic, pile) in enumerate(buckets[d].items(), start=1):
            if pile:
                key = (d, topic)
                built[d] += cluster.build_arguments(d, topic, slot, pile, points[key], unplaced[key], merged[key], commenter)
        built[d].sort(key=lambda a: a.unclustered)  # grouped arguments first, in a stable order, for numbering
    split = [d for d in docket_ids if len([t for t in buckets[d] if buckets[d][t]]) > 1]
    before = {d: sum(not a.unclustered for a in built[d]) for d in docket_ids}
    # a docket with more arguments than one call holds is joined in steps: chunks first, then their results
    pending = {d: built[d] for d in split}
    step = 0
    while pending:
        step += 1
        chunks = {d: cluster.join_chunks(arguments, args.join_max, step) for d, arguments in pending.items()}
        across = {(d, i): cluster.across_request(chunk, rules[d], model_defaults=defaults)
                  for d, parts in chunks.items() for i, chunk in enumerate(parts)}
        results = await run((r for r in across.values() if r), f"round 6, join arguments across topics (step {step})")
        for d, parts in chunks.items():
            commenter = {c.comment_id: (c.commenter_group or "other") for c in dockets[d].comments}
            joined = []
            for i, chunk in enumerate(parts):
                request = across[(d, i)]
                grouping = cluster.parse_merge(results.get(request.key) if request else None, len(chunk))
                joined += [a for a in cluster.combine_across(d, chunk, grouping, commenter) if not a.unclustered]
            alone = [a for a in pending[d] if a.unclustered]
            before_step = sum(len(chunk) for chunk in parts)
            worth_another = before_step - len(joined) >= max(1, cluster.JOIN_MIN_SHRINK * before_step)
            if len(parts) > 1 and worth_another and step < cluster.JOIN_MAX_STEPS:
                pending[d] = joined + alone  # join the results of this step again, dealt out differently
                continue
            # done: one call held them all, a step joined too few to go on, or the steps ran out. Unclustered ones last
            keep = [cluster.Merged("", "", [n]) for n in range(1, len(joined) + 1)]
            built[d] = cluster.combine_across(d, joined + alone, keep, commenter)
            del pending[d]

    suffix = f"_{args.tag}" if args.tag else ""
    share = lambda kept, total: f"{100 * kept / total:5.1f}% of {total:<5}" if total else f"{'n/a':>15}"  # noqa: E731
    print(f"\n{'docket':26} {'claims':>6} {'topics':>6} {'points':>6} {'args':>5} {'alone':>6} {'largest':>8} "
          f"| {'together, by point':>19} {'by argument':>15} | {'apart, by point':>16} {'by argument':>15}")
    keys = ["together", "kept_point", "kept_argument", "apart", "sep_point", "sep_argument"]
    totals = dict(claims=0, points=0, arguments=0, alone=0, **{k: 0 for k in keys})
    for d in docket_ids:
        arguments = built[d]
        by_id = {c.claim_id: c for c in claims[d]}
        (base / d / f"arguments{suffix}.jsonl").write_text("".join(a.model_dump_json() + "\n" for a in arguments), encoding="utf-8")
        # what these arguments were built from, so run_docket.py can reuse them instead of clustering again
        (base / d / f"arguments{suffix}.meta.json").write_text(json.dumps(
            {"claims_sha256": claims_digest(base / d / f"{name}.jsonl"), "settings": settings(args),
             "complete": not failures}, indent=1), encoding="utf-8")
        (base / d / f"arguments{suffix}.md").write_text(render(dockets[d], arguments, by_id), encoding="utf-8")

        grouped = [a for a in arguments if not a.unclustered]
        alone = len(arguments) - len(grouped)
        argument_of = {claim_id: a.argument_id for a in arguments for claim_id in a.claim_ids}
        assert len(argument_of) == len(claims[d]), "every claim must land in exactly one argument"
        point_of = dict(argument_of)  # an unplaced claim is its own point
        for a in grouped:
            for number, point in enumerate(a.points):
                point_of.update({claim_id: f"{a.argument_id}#{number}" for claim_id in point.claim_ids})
        row = {k: 0 for k in keys}
        if (base / d / "matches.jsonl").exists():
            matches = [judge.Match(**r) for r in read_jsonl(base / d / "matches.jsonl")]
            by_point, by_argument = pair_agreement(matches, point_of), pair_agreement(matches, argument_of)
            row = dict(together=by_point["together"], kept_point=by_point["together_kept"], kept_argument=by_argument["together_kept"],
                       apart=by_point["apart"], sep_point=by_point["apart_kept"], sep_argument=by_argument["apart_kept"])
        n_points = sum(len(a.points) for a in grouped)
        print(f"{d:26} {len(claims[d]):>6} {len([t for t in buckets[d] if t]):>6} {n_points:>6} {len(grouped):>5} {alone:>6} "
              f"{max((len(a.claim_ids) for a in grouped), default=0):>8} "
              f"| {share(row['kept_point'], row['together']):>19} {share(row['kept_argument'], row['together']):>15} "
              f"| {share(row['sep_point'], row['apart']):>16} {share(row['sep_argument'], row['apart']):>15}"
              + (f"   ({before[d]} arguments before joining across topics)" if d in split else ""))
        for k, value in dict(claims=len(claims[d]), points=n_points, arguments=len(grouped), alone=alone, **row).items():
            totals[k] += value
    print(f"{'TOTAL':26} {totals['claims']:>6} {'':>6} {totals['points']:>6} {totals['arguments']:>5} {totals['alone']:>6} {'':>8} "
          f"| {share(totals['kept_point'], totals['together']):>19} {share(totals['kept_argument'], totals['together']):>15} "
          f"| {share(totals['sep_point'], totals['apart']):>16} {share(totals['sep_argument'], totals['apart']):>15}")
    print(f"\n{100 * totals['alone'] / max(totals['claims'], 1):.1f}% of claims fitted no point. "
          f"{totals['claims']} claims became {totals['points']} points in {totals['arguments']} arguments.")
    print("'together': pairs of claims the judge matched to the same agency point, and the share that share a point, or an argument.")
    print("'apart': pairs matched to different agency points, and the share kept in different points, or arguments.")
    print(f"wrote arguments{suffix}.jsonl and arguments{suffix}.md in each docket folder under {base}/")
    if failures:
        print(f"\nWARNING: {len(failures)} call(s) failed even after a retry: "
              + "; ".join(f"{n} in {label}" for label, n in Counter(label for label, _ in failures).items())
              + ". The claims or points they covered were left ungrouped, so these arguments are incomplete. "
              "Run the same command again to retry them; everything else comes from the cache.")
    print("\nspend so far:")
    for line in llm.store.summary():
        if line["purpose"].startswith("cluster"):
            print(f"  {line['bucket']:12} {line['purpose']:26} {line['model']:18} {line['mode']:8} "
                  f"calls={line['calls']:<5} ${line['cost_usd']:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
