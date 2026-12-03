"""Write the summary report for each docket from its arguments, and check it.

The writer drafts an overview and the sections, and a small call labels the overall sentiment. Code then checks every
statement (it must cite something, state no quantity of commenters, use no number its sources lack, and not cite both
sides), removes the ones that fail, and adds all counts.

Needs arguments.jsonl in data/runs/<list>/<docket>/ (scripts/run_cluster.py).

Usage, from the project root (needs ANTHROPIC_API_KEY):

    python scripts/run_report.py --dockets configs/dockets/dev_small.txt --mode live

The summary covers the arguments and points that code chooses: those made in several comments, and for a finished
rule those the agency answered.

Writes report_selective.md (the summary), report_selective.json (its statements, for comparing runs) and
report_arguments.md (every argument, with points and quotes) in each docket folder. Add --dry-run to see the
projected cost of the first round.

A rule can be open or finished. For a finished rule the sections cover only the arguments and points made in several
comments and those the agency answered (code chooses them; the writer still sees no agency text), and the summary gets
one more section, "What the agency answered":
the points the agency accepted and the most widely made points it did not accept. A file report_agency.md has every
matched answer in the agency's own words. Both are built in code from data/reference/<docket>.jsonl
(scripts/build_reference.py) and matches.jsonl (scripts/run_eval.py); the writer never sees the agency's text.
When either file is missing the rule is treated as open: the sections then cover only the arguments and points made
in several comments (5% of the comments, at least 2), and the rest are in report_arguments.md. --no-agency treats every
rule as open and writes
report_<style>_open.md, so the two versions of a finished rule's report sit side by side.
"""
import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.budgets import BUDGETS  # noqa: E402
from pca.data.assemble import fill_commenter_groups, load_labelled_docket  # noqa: E402
from pca.evaluation.judge import Match  # noqa: E402
from pca.evaluation.reference import scored  # noqa: E402
from pca.llm import LLM  # noqa: E402
from pca.schemas import Argument, Claim, ReferenceClaim  # noqa: E402
from pca.steps import agency, report_check, sampling, writer  # noqa: E402
from pca.steps.verifier import rule_name  # noqa: E402
from pca.store import Store  # noqa: E402


def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def facts_for(docket, claims, arguments, plan=None) -> list[tuple[str, str]]:
    """The facts block, computed from the data. plan: how a sampled docket was read; counts that rest on it are weighted."""
    sampled = plan is not None and plan.sampled
    weights = plan.weights if sampled else sampling.Weights()
    read = set(plan.read) if plan is not None else {c.comment_id for c in docket.comments}
    grouped = [a for a in arguments if not a.unclustered]
    with_claims = {c.comment_id for c in claims}
    cut = sum(c.truncated for c in docket.comments if c.comment_id in read)
    by_comment: dict[str, Counter] = {}
    for claim in claims:
        by_comment.setdefault(claim.comment_id, Counter())[claim.stance] += 1
    leaning, kinds = Counter(), Counter()
    for comment_id, votes in by_comment.items():
        leaning[votes.most_common(1)[0][0]] += weights.weight.get(comment_id, 1.0)
    for c in docket.comments:
        if c.comment_id in with_claims:
            kinds[c.commenter_group or "other"] += weights.weight.get(c.comment_id, 1.0)
    estimate = sampled and bool(weights.estimated)

    def number(n: float) -> str:
        return f"about {sampling.rounded(n):,}" if estimate else f"{int(round(n)):,}"

    rows = [("Comments in the docket", f"{len(docket.comments) + len(docket.unreadable_comments):,}")]
    if sampled:
        rows += [("Comments read", f"{len(plan.read):,}"), ("Which comments were read", plan.describe())]
    rows += [
        ("Comments with at least one claim", number(weights.of(with_claims)) if sampled else str(len(with_claims))),
        ("Comments that could not be read", f"{len(docket.unreadable_comments):,}"),
        ("Long comments read only in part", f"{cut:,}"),
        ("Claims extracted", f"{len(claims):,}"),
        ("Arguments, and points made for them", f"{len(grouped):,} arguments, {sum(len(a.points) for a in grouped):,} points"),
        ("Comments by main stance", ", ".join(f"{number(n)} {stance}" for stance, n in leaning.most_common())),
        ("Comments by kind of commenter", ", ".join(f"{number(n)} {kind}" for kind, n in kinds.most_common())),
    ]
    return rows


async def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--dockets", required=True, help="file with one docket ID per line")
    parser.add_argument("--config", default="both readers", help="which configuration's claims the arguments were built from")
    parser.add_argument("--tag", default="", help="suffix of the arguments file to read, and of the report written")
    parser.add_argument("--mode", choices=["live", "batch"], default="batch")
    parser.add_argument("--bucket", choices=sorted(BUDGETS), default="development")
    parser.add_argument("--runs", default="data/runs")
    parser.add_argument("--cache", default=".cache/pca.db")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-agency", action="store_true", help="treat every rule as open: leave out what the agency answered")
    parser.add_argument("--reference", default="data/reference", help="folder with the agency points of finished rules")
    args = parser.parse_args(argv)
    batch = args.mode == "batch"
    suffix = f"_{args.tag}" if args.tag else ""
    name = f"report_{writer.STYLE}{'_open' if args.no_agency else ''}{suffix}"  # --no-agency writes beside the finished-rule report

    docket_ids = Path(args.dockets).read_text().split()
    base = Path(args.runs) / Path(args.dockets).stem
    llm = LLM(Store(args.cache), bucket=args.bucket, budget_usd=BUDGETS[args.bucket])
    dockets, claims, arguments, plans = {}, {}, {}, {}
    for d in docket_ids:
        path = base / d / f"arguments{suffix}.jsonl"
        if not path.exists():
            raise SystemExit(f"{path} is missing. Run scripts/run_cluster.py on this list first.")
        dockets[d] = load_labelled_docket(d)
        fill_commenter_groups(dockets[d], base / d / "commenters.json")  # only for dockets DOCKET has no labels for
        arguments[d] = [Argument(**row) for row in read_jsonl(path)]
        if (base / d / "plan.json").exists():  # written by run_docket.py
            plans[d] = sampling.Plan.load(base / d / "plan.json")
            if plans[d].sampled:  # every argument and point gets the number of comments it stands for
                group_of = {c.comment_id: (c.commenter_group or "other") for c in dockets[d].comments}
                sampling.apply(arguments[d], plans[d].weights, group_of)
        claims[d] = [Claim(**row) for row in read_jsonl(base / d / f"{args.config.replace(' ', '_')}.jsonl")]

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

    # ---- finished rules: what the agency answered, and so which arguments the body covers ----
    # ---- which arguments and points the sections cover (selective style) ----
    # Widely made ones always; for a finished rule also those the agency answered. Chosen in code, so the same docket
    # gives the same choice on every run.
    answers, chosen, points, bar, floor = {}, {}, {}, {}, {}
    for d in docket_ids:
        reference_path, matches_path = Path(args.reference) / f"{d}.jsonl", base / d / "matches.jsonl"
        if not args.no_agency and reference_path.exists() and matches_path.exists():
            answers[d] = agency.build(scored([ReferenceClaim(**row) for row in read_jsonl(reference_path)]),
                                      [Match(**row) for row in read_jsonl(matches_path)], arguments[d], dockets[d].final_rules)
        bar[d] = agency.many(len(dockets[d].comments))  # "widely made" rises with the size of the docket
        floor[d] = agency.answered_floor(len(dockets[d].comments))  # 1 below 200 comments
        chosen[d] = agency.selected(answers.get(d, []), arguments[d], bar[d], floor[d])
        points[d] = agency.selected_points(answers.get(d, []), arguments[d], bar[d], floor[d])

    # ---- round 1: the writer ----
    # (docket, kind, topic, part...) -> (request, arguments shown, points listed, heading in the report). A topic with more
    # chosen points than one call can answer is written in parts (writer.section_parts). A part that holds one argument
    # on its own goes under that argument's title, so the parts of one large argument read as one block
    calls = {}
    for d in docket_ids:
        rule = rule_name(dockets[d])
        made = writer.build_request(arguments[d], "overview", rule)
        if made:
            calls[(d, "overview", "")] = (*made, None, "")
        for topic in dict.fromkeys(a.topic for a in writer.ranked(arguments[d])):
            pile = [a for a in arguments[d] if a.topic == topic and (d not in chosen or a.argument_id in chosen[d])]
            parts = writer.section_parts(pile, points.get(d))
            for part, (shown, listed) in enumerate(parts):
                made = writer.build_request(shown, "sections", rule, topic, chosen=d in chosen, points=listed)
                heading = shown[0].title if len(parts) > 1 and len(shown) == 1 and not topic else topic
                if made:
                    calls[(d, "sections", topic, part)] = (*made, listed, heading)
    # the overall sentiment: one small call per docket, shown the counted stances
    facts = {d: facts_for(dockets[d], claims[d], arguments[d], plans.get(d)) for d in docket_ids}
    stances = {d: dict(facts[d])["Comments by main stance"] for d in docket_ids}
    moods = {d: writer.sentiment_request(arguments[d], stances[d], rule_name(dockets[d])) for d in docket_ids}
    moods = {d: request for d, request in moods.items() if request}
    first_round = [request for request, *_ in calls.values()] + list(moods.values())
    print(f"bucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        print(f"round 1 would be {len(first_round)} calls, projected "
              f"${llm.projected_cost(first_round, batch=batch):.2f} ({args.mode})")
        return
    results = await run(first_round, "round 1, write", record=False)
    # a sections call whose answer failed, usually cut off at its output limit: write it again in halves, then quarters
    ok = lambda request: bool(results.get(request.key) and results[request.key].ok)  # noqa: E731
    for depth in range(2):
        again, replaced = {}, {}
        for key, (request, shown, listed, heading) in calls.items():
            halves = writer.halve_part(shown, listed) if key[1] == "sections" and not ok(request) else []
            parts = {}
            for i, (part_shown, part_listed) in enumerate(halves):
                made = writer.build_request(part_shown, "sections", rule_name(dockets[key[0]]), key[2], chosen=key[0] in chosen,
                                            points=part_listed)
                if made:
                    parts[key + (i,)] = (*made, part_listed, heading)
            again.update(parts)
            replaced.update(parts if parts else {key: (request, shown, listed, heading)})
        if not again:
            break
        results.update(await run([request for request, *_ in again.values()],
                                 f"round 1, write {len(again)} halves of sections that failed", record=False))
        calls = replaced
    failures.extend(("round 1, write", request.purpose)
                    for request in [r for r, *_ in calls.values()] + list(moods.values()) if not ok(request))
    sentiment = {d: writer.parse_sentiment(results.get(request.key)) for d, request in moods.items()}
    drafted = {key: writer.parse(results.get(request.key), key[1], shown, listed if key[1] == "sections" else None)
               for key, (request, shown, listed, _) in calls.items()}

    # ---- the check, in code ----
    by_id = {d: {a.argument_id: a for a in arguments[d]} for d in docket_ids}
    reworded = Counter()
    for key, sections in drafted.items():
        reworded[key[0]] += report_check.apply_code_check(sections, by_id[key[0]])

    print(f"\n{'docket':26} {'args':>5} {'written':>8} {'kept':>5} {'removed':>8} "
          f"{'2+ comment arguments cited':>27} {'all arguments cited':>20} {'words':>6}")
    totals = Counter()
    words = {}
    answered = {}
    for d in docket_ids:
        overview = drafted.get((d, "overview", ""), [])
        body = []  # (heading, sections): the parts of one topic, or of one large argument, under one heading
        for key, sections in drafted.items():
            if key[0] == d and key[1] == "sections":
                heading = calls[key][3]
                if body and body[-1][0] == heading:
                    body[-1] = (heading, body[-1][1] + sections)
                else:
                    body.append((heading, sections))
        every = report_check.all_statements(overview) + [st for _, sections in body for st in report_check.all_statements(sections)]
        by_code = sum(1 for st in every if st.problems)
        kept = [st for st in every if not st.problems]
        cited = {i for st in kept for i in st.argument_ids}  # an argument counts as covered when it or one of its points is cited
        wide = [a for a in arguments[d] if not a.unclustered and writer.size(a) > 1]
        covered = sum(a.argument_id in cited for a in wide)
        claims_by_id = {c.claim_id: c for c in claims[d]}

        def quote_of(argument, docket=dockets[d], claims_by_id=claims_by_id):
            source = argument.points[0].claim_ids[0] if argument.points else argument.claim_ids[0]
            claim = claims_by_id.get(source)
            if claim is None:
                return None
            text = " ".join(docket.comment(claim.comment_id).quote(claim.sentence_ids).split())
            return (text[:500] + ("..." if len(text) > 500 else ""), claim.comment_id)

        title = dockets[d].title or d
        facts_here = list(facts[d])
        after_body = []
        if d in answers:
            after_body = agency.render_summary(answers[d], arguments[d], f"report_agency{suffix}.md", bar[d])
            (base / d / f"report_agency{suffix}.md").write_text(agency.render_detail(title, answers[d], arguments[d]), encoding="utf-8")
            in_chosen = [a for a in writer.ranked(arguments[d]) if a.argument_id in chosen[d]]
            answered[d] = {**agency.stats(answers[d], arguments[d], bar[d]), "chosen": len(chosen[d]), "bar": bar[d],
                           "chosen_cited": len(chosen[d] & cited), "arguments": len(writer.ranked(arguments[d])),
                           "points_listed": sum(len(points[d][a.argument_id]) for a in in_chosen),
                           "points": sum(len(a.points) for a in in_chosen)}
            facts_here.append(("Final rule", f"Published. The sections below cover the arguments and points made in at least {bar[d]:,} "
                               "comments, and those the agency answered"
                               + (f" that at least {floor[d]:,} comments made" if floor[d] > 1 else "")
                               + ". What the agency answered is at the end"))
        else:
            why = "Left out of this run" if args.no_agency else "Not in the data"
            covers = (f" The sections below cover the arguments and points made in at least {bar[d]:,} comments; "
                      f"the rest are in report_arguments{suffix}.md") if d in chosen else ""
            facts_here.append(("Final rule", f"{why}. This summary covers the comments only.{covers}"))
        mood = sentiment.get(d)
        report = writer.render(title, facts_here, overview, body, arguments[d], f"report_arguments{suffix}.md", after_body,
                               sentiment=mood[0] if mood else "", stance_counts=stances[d],
                               weights=plans[d].weights if d in plans and plans[d].sampled else None)
        (base / d / f"sentiment{suffix}.json").write_text(json.dumps(
            {"sentiment": mood[0] if mood else None, "reason": mood[1] if mood else None, "stance_counts": stances[d]}, indent=1),
            encoding="utf-8")
        (base / d / f"{name}.md").write_text(report, encoding="utf-8")
        (base / d / f"report_arguments{suffix}.md").write_text(writer.render_appendix(title, arguments[d], quote_of), encoding="utf-8")
        (base / d / f"{name}.json").write_text(json.dumps([
            {"where": key[1] if key[1] == "overview" else (section.heading or key[2]), "text": st.text,
             "sources": [[argument_id, k] for argument_id, k in st.sources], "comments": writer.comments_behind(st, by_id[d]),
             "problems": st.problems}
            for key, sections in drafted.items() if key[0] == d for section in sections for st in section.statements], indent=1),
            encoding="utf-8")
        words[d] = len(report.split())
        everything = writer.ranked(arguments[d])
        covered_all = sum(a.argument_id in cited for a in everything)
        print(f"{d:26} {len(everything):>5} {len(every):>8} {len(kept):>5} {by_code:>8} "
              f"{f'{covered} of {len(wide)}':>27} {f'{covered_all} of {len(everything)}':>20} {words[d]:>6}")
        totals.update(written=len(every), kept=len(kept), by_code=by_code, covered=covered, wide=len(wide),
                      covered_all=covered_all, everything=len(everything), words=words[d])
    print(f"{'TOTAL':26} {'':>5} {totals['written']:>8} {totals['kept']:>5} {totals['by_code']:>8} "
          f"{str(totals['covered']) + ' of ' + str(totals['wide']):>27} "
          f"{str(totals['covered_all']) + ' of ' + str(totals['everything']):>20} {totals['words']:>6}")
    print("\n'removed': statements that cite nothing, state a quantity of commenters, use a number not in their sources, "
          "or cite both sides.")
    print(f"{sum(reworded.values())} statements that began 'Commenters ...' with one comment behind them were reworded to 'A commenter ...'.")
    print("removed statements are not shown in the report; they are in the JSON file with the reason.")
    if failures:
        print(f"\nWARNING: {len(failures)} writer call(s) failed even after a retry, so parts of these reports are missing. "
              "Run the same command again to retry them; everything else comes from the cache.")
    print("\noverall sentiment (the model's label; the counts are from the data):")
    for d in docket_ids:
        print(f"  {d:26} {(sentiment.get(d) or ('no label',))[0]:10} {stances[d]}")
    print(f"wrote {name}.md, {name}.json and report_arguments{suffix}.md "
          f"in each docket folder under {base}/")
    if answered:
        print(f"\nfinished rules, what the agency answered (report_agency{suffix}.md):")
        print(f"{'docket':26} {'agency points':>14} {'matched':>8} {'points answered':>16} {'accepted':>9} {'widely made, not accepted':>26} "
              f"{'arguments chosen for the body':>30} {'of them cited':>14} {'their points listed':>20} {'widely made = at least':>23}")
        for d, n in answered.items():
            print(f"{d:26} {n['agency_points']:>14} {n['agency_points_matched']:>8} {n['points_answered']:>16} {n['accepted']:>9} "
                  f"{n['widely_made_not_accepted']:>26} {str(n['chosen']) + ' of ' + str(n['arguments']):>30} {n['chosen_cited']:>14} "
                  f"{str(n['points_listed']) + ' of ' + str(n['points']):>20} {str(n['bar']) + ' comments':>23}")
        print("the body of a finished rule's summary covers arguments and points that are widely made, and those the agency answered")
        print(f"the summary shows up to {agency.ACCEPTED_SHOWN} accepted points and {agency.REJECTED_SHOWN} not accepted; "
              f"'widely made' is {agency.MANY_SHARE:.0%} of the comments read, and never fewer than {agency.MANY}")
    open_rules = [d for d in docket_ids if d not in answered]
    if open_rules:
        print(f"\ntreated as open rules (no agency answers): {', '.join(open_rules)}")
        for d in open_rules:
            if d in chosen:
                listed = sum(len(points[d][a]) for a in chosen[d])
                print(f"  {d:26} sections cover {len(chosen[d])} of {len(writer.ranked(arguments[d]))} arguments and {listed} points, "
                      f"each made in at least {bar[d]} comments")
    print("\nspend so far:")
    for line in llm.store.summary():
        if line["purpose"].startswith(("writer", "report")):
            print(f"  {line['bucket']:12} {line['purpose']:18} {line['model']:18} {line['mode']:8} calls={line['calls']:<5} ${line['cost_usd']:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
