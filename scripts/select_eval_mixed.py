"""Pick the evaluation set across docket sizes, and estimate what running it costs.

The first evaluation list (eval_small.txt) only had dockets with 8 to 40
comments. On the dev set that is the range where one call and the per-comment
readers tie, and the readers pull ahead on dockets with 100 or more comments.
So the evaluation needs every size.

Three groups by number of comments: small (8-40), medium (41-99), large (100+).
Within a group the draw is random with a fixed seed and a cap per agency, never
by hand and never by cost, so the set is not tilted toward easy dockets. Small
dockets are drawn from eval_small.txt, whose reference is already built.
Dockets used during development are left out.

Usage, from the project root (no API calls, no network):

    python scripts/select_eval_mixed.py
    python scripts/select_eval_mixed.py --small 6 --medium 4 --large 3     # a cheaper set
"""
import argparse
import csv
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca import baselines  # noqa: E402
from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.evaluation.sizes import GROUPS, group_of  # noqa: E402
from pca.llm import MEASURED_CHARS_PER_TOKEN, SONNET  # noqa: E402
from pca.steps import reader  # noqa: E402

SEED = 20261202
DEVELOPMENT_LISTS = ["dev.txt", "dev_small.txt", "scale_small.txt"]


def draw(rows, count, cap, rng):
    """Random order, then take dockets while no agency exceeds the cap. Relax the cap if it leaves seats empty."""
    rows = sorted(rows, key=lambda r: r["docket_id"])
    rng.shuffle(rows)
    chosen, per_agency = [], Counter()
    for limit in (cap, 10**9):
        for row in rows:
            if len(chosen) < count and row not in chosen and per_agency[row["agency"]] < limit:
                chosen.append(row)
                per_agency[row["agency"]] += 1
    return chosen


def estimate(docket_id):
    """Rough batch cost of one docket, from formulas fitted to the dev and scale runs."""
    tokens = lambda chars: chars / MEASURED_CHARS_PER_TOKEN  # noqa: E731
    docket = load_labelled_docket(docket_id)
    requests = {r.key: r for r in reader.flatten(reader.build_requests(docket, SONNET))}  # identical comments are one call
    calls = len(requests)
    system = tokens(len(next(iter(requests.values())).system)) if requests else 0
    user = sum(tokens(len(r.user)) for r in requests.values())
    provisions = tokens(len(reader.provision_listing(docket.provisions)))
    output = 280 * calls + 0.15 * user
    sonnet = (calls * system + user + 5 * output + 0.1 * calls * provisions) / 1e6
    model, defaults, cap = baselines.VARIANTS["single sonnet full"]
    single_request = baselines.build_request(docket, model, defaults, cap)
    single_input = tokens(len(single_request.system) + len(single_request.context) + len(single_request.user))
    single = (single_input + 5 * (3000 + 200 * len(docket.comments))) / 1e6
    rule_chars = sum(len(rule.text) for rule in docket.final_rules)
    points = max(10, rule_chars / 4500)                   # scored reference points, a rough guess from rule length
    judge = points * 3 * 0.0011
    reference = tokens(rule_chars) * 0.10 / 1e6 * 1.3     # Haiku, live, with chunk overlap
    return dict(comments=len(docket.comments), reader_calls=calls, parts=sum(len(reader.split_parts(c.sentences)) > 1 for c in docket.comments),
                text_k_tokens=round(user / 1000), single_prompt_k_tokens=round(single_input / 1000),
                final_rule_k_chars=round(rule_chars / 1000), est_points=round(points),
                usd_sonnet_reader=sonnet, usd_haiku_reader=sonnet / 20, usd_single_call=single, usd_judge=judge,
                usd_reference=reference)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pool", default="configs/dockets/pool.csv")
    parser.add_argument("--out", default="configs/dockets")
    parser.add_argument("--small", type=int, default=8)
    parser.add_argument("--medium", type=int, default=6)
    parser.add_argument("--large", type=int, default=3)
    parser.add_argument("--agency-cap", type=int, default=2, help="most dockets one agency may have within a size group")
    args = parser.parse_args()

    out = Path(args.out)
    used = {d for name in DEVELOPMENT_LISTS if (out / name).exists() for d in (out / name).read_text().split()}
    with_reference = set((out / "eval_small.txt").read_text().split())
    with open(args.pool, encoding="utf-8") as handle:
        rows = [r for r in csv.DictReader(handle)
                if int(r["n_final_rule_docs"]) <= 2 and r["docket_id"] not in used]
    by_group = {name: [r for r in rows if group_of(int(r["n_comments"])) == name] for name in GROUPS}
    by_group["small"] = [r for r in by_group["small"] if r["docket_id"] in with_reference]

    rng = random.Random(SEED)
    wanted = {"small": args.small, "medium": args.medium, "large": args.large}
    table, totals = [], Counter()
    for name in GROUPS:
        chosen = draw(by_group[name], wanted[name], args.agency_cap, rng)
        print(f"\n{name}: {len(chosen)} of {len(by_group[name])} available")
        for row in sorted(chosen, key=lambda r: int(r["n_comments"])):
            numbers = estimate(row["docket_id"])
            cost = sum(v for k, v in numbers.items() if k.startswith("usd_"))
            new_reference = row["docket_id"] not in with_reference
            table.append(dict(docket_id=row["docket_id"], group=name, agency=row["agency"], needs_reference=int(new_reference),
                              **{k: (round(v, 3) if k.startswith("usd_") else v) for k, v in numbers.items()},
                              usd_total=round(cost, 2)))
            for key, value in numbers.items():
                if key.startswith("usd_"):
                    totals[(name, key)] += value
                    totals[("all", key)] += value
            print(f"  {row['docket_id']:26} comments={numbers['comments']:4} calls={numbers['reader_calls']:4} "
                  f"long={numbers['parts']:2} single_prompt={numbers['single_prompt_k_tokens']:4}K "
                  f"rule={numbers['final_rule_k_chars']:4}K chars  about ${cost:.2f}")

    print("\nestimated cost in batch mode (rough):")
    keys = ["usd_sonnet_reader", "usd_haiku_reader", "usd_single_call", "usd_judge", "usd_reference"]
    print(f"  {'group':8} " + " ".join(f"{k[4:]:>14}" for k in keys) + f" {'total':>8}")
    for name in [*GROUPS, "all"]:
        print(f"  {name:8} " + " ".join(f"{totals[(name, k)]:>14.2f}" for k in keys)
              + f" {sum(totals[(name, k)] for k in keys):>8.2f}")

    (out / "eval_mixed.txt").write_text("\n".join(r["docket_id"] for r in table) + "\n")
    with open(out / "eval_mixed.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0].keys()))
        writer.writeheader()
        writer.writerows(table)
    print(f"\nwrote {out}/eval_mixed.txt ({len(table)} dockets) and eval_mixed.csv")


if __name__ == "__main__":
    main()
