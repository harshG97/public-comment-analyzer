"""Build Reference A: the agency's own account of the comments, per docket.

Reads each docket's final rule from the local Mirrulations copy, asks a model
to mark where the agency describes a comment, and writes the result to
data/reference/<docket>.jsonl plus a spot-check file to read by eye.

Usage, from the project root (needs ANTHROPIC_API_KEY):

    python scripts/build_reference.py --dockets configs/dockets/dev_small.txt --mode live
    python scripts/build_reference.py --dockets configs/dockets/eval_small.txt --mode batch --bucket evaluation

Add --dry-run to see the projected cost without calling the API.
"""
import argparse
import asyncio
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.mirrulations import MirrulationsStore  # noqa: E402
from pca.evaluation.reference import assemble, build_requests, scored  # noqa: E402
from pca.llm import HAIKU, LLM, SONNET  # noqa: E402
from pca.store import Store  # noqa: E402

BUDGETS = {"development": 10.0, "evaluation": 10.0}


def clip(text, limit=700):
    return text if len(text) <= limit else text[:limit] + " [...]"


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dockets", required=True, help="file with one docket ID per line")
    parser.add_argument("--mode", choices=["live", "batch"], default="live")
    parser.add_argument("--model", choices=["haiku", "sonnet"], default="haiku")
    parser.add_argument("--bucket", choices=sorted(BUDGETS), default="development")
    parser.add_argument("--out", default="data/reference")
    parser.add_argument("--cache", default=".cache/pca.db", help="SQLite file for the result cache and cost ledger")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    model = HAIKU if args.model == "haiku" else SONNET
    docket_ids = Path(args.dockets).read_text().split()
    mirror = MirrulationsStore("data/mirrulations")
    llm = LLM(Store(args.cache), bucket=args.bucket, budget_usd=BUDGETS[args.bucket])

    dockets = {docket_id: mirror.load_docket(docket_id) for docket_id in docket_ids}
    prepared = {docket_id: build_requests(docket, model) for docket_id, docket in dockets.items()}
    requests = [entry.request for entries in prepared.values() for entry in entries]
    projected = llm.projected_cost(requests, batch=args.mode == "batch")
    print(f"{len(docket_ids)} dockets, {len(requests)} calls on {model}, "
          f"projected cost ${projected:.2f} ({args.mode}), "
          f"bucket '{args.bucket}' has ${llm.remaining():.2f} left")
    if args.dry_run:
        return

    results = await (llm.run_batch(requests) if args.mode == "batch" else llm.call_many(requests))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    everything, low = [], []
    print(f"\n{'docket':28} {'rules':>5} {'calls':>5} {'failed':>6} {'passages':>8} {'points':>6} {'scored':>6}  origins")
    for docket_id, docket in dockets.items():
        claims, failed = assemble(docket, prepared[docket_id], results)
        with open(out / f"{docket_id}.jsonl", "w", encoding="utf-8") as handle:
            for claim in claims:
                handle.write(claim.model_dump_json() + "\n")
        usable = scored(claims)
        if len(usable) < 3:
            low.append(docket_id)
        everything.extend((docket, claim) for claim in usable)
        rules = len({entry.rule.document_id for entry in prepared[docket_id]})
        origins = dict(Counter(claim.origin for claim in claims))
        passages = len({(claim.document_id, tuple(claim.sentence_ids)) for claim in claims})
        print(f"{docket_id:28} {rules:>5} {len(prepared[docket_id]):>5} {failed:>6} "
              f"{passages:>8} {len(claims):>6} {len(usable):>6}  {origins}")

    random.Random(7).shuffle(everything)
    lines = ["# Reference A spot check", "",
             "Read each item and ask: is the first quote really the agency describing a comment,",
             "and is the point one thing the commenter said in it? A passage with several points",
             "appears once per point. Note the numbers of any that are wrong.", ""]
    for number, (docket, claim) in enumerate(everything[:20], start=1):
        rule = next(r for r in docket.final_rules if r.document_id == claim.document_id)
        text_of = {s.idx: s.text for s in rule.sentences}
        answer = " ".join(text_of[i] for i in claim.response_sentence_ids) or "(not in the excerpt)"
        lines += [
            f"## {number}. {claim.docket_id}  ({claim.origin}, {claim.disposition})",
            f"**Point:** {claim.summary}", f"**Commenters:** {claim.commenters or 'not stated'}", "",
            f"**Agency's description of the comment** (sentences {claim.sentence_ids}):",
            f"> {clip(claim.text)}", "", "**Agency's answer:**", f"> {clip(answer)}", "",
        ]
    name = Path(args.dockets).stem
    (out / f"spotcheck_{name}.md").write_text("\n".join(lines), encoding="utf-8")

    print(f"\nwrote {len(dockets)} files to {out}/ and {out}/spotcheck_{name}.md")
    if low:
        print(f"dockets with fewer than 3 scored items (candidates to swap): {low}")
    print("\nspend so far:")
    for row in llm.store.summary():
        print(f"  {row['bucket']:12} {row['purpose']:14} {row['model']:18} {row['mode']:12} "
              f"calls={row['calls']:<5} in={row['input_tokens']:<9} out={row['output_tokens']:<8} ${row['cost_usd']:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
