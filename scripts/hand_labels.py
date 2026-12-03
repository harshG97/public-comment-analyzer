"""Hand labels: check the verifier and the match judge against a person.

Two models disagree on where "the claim says more than the commenter did"
begins, and the match judge has never been checked by hand. Both questions
need a human answer. This script writes two short sheets to fill in, with the
models' answers hidden, and then scores the models against the labels.

Usage, from the project root (no API calls):

    python scripts/hand_labels.py make      # writes data/labels/hand/verifier_sheet.md and judge_sheet.md
    python scripts/hand_labels.py score     # after typing a letter after each "Label:" line
    python scripts/hand_labels.py variants  # try other verifier models and prompts on the labelled claims (needs ANTHROPIC_API_KEY)

It reads data/runs/dev_small/, so run_eval.py and run_verify.py (with --models sonnet,haiku) must have run there.
"""
import argparse
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.schemas import Claim, ReferenceClaim, Verdict  # noqa: E402
from pca.steps import verifier  # noqa: E402
from pca.steps.verifier import shown_sentences  # noqa: E402

SEED = 20261202
OUT = Path("data/labels/hand")
VERIFIER_LETTERS = {"S": "supported", "C": "citation", "O": "overstated", "N": "unsupported"}
JUDGE_LETTERS = {"S": "same", "R": "related", "N": "neither"}
SOURCES = ["single_sonnet_full", "haiku_reader", "sonnet_reader", "both_readers"]


def read_jsonl(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def flagged(label):
    return label in ("overstated", "unsupported")


def take(rng, items, count):
    items = sorted(items)
    rng.shuffle(items)
    return items[:count]


def make(base: Path, docket_ids):
    rng = random.Random(SEED)
    dockets = {d: load_labelled_docket(d) for d in docket_ids}
    claims = {c["claim_id"]: Claim(**c) for d in docket_ids for name in SOURCES for c in read_jsonl(base / d / f"{name}.jsonl")}
    verdicts = {name: {v["claim_id"]: Verdict(**v) for d in docket_ids for v in read_jsonl(base / d / f"verdicts_{name}.jsonl")}
                for name in ("sonnet", "haiku")}
    def short(claim_id):  # keep the sheet readable in one sitting: claims with a few, short cited sentences
        claim = claims[claim_id]
        quote = dockets[claim.docket_id].comment(claim.comment_id).quote(claim.sentence_ids)
        return len(claim.sentence_ids) <= 4 and len(quote) <= 900

    both = sorted(i for i in set(verdicts["sonnet"]) & set(verdicts["haiku"]) if short(i))
    label = lambda name, claim_id: verdicts[name][claim_id].label  # noqa: E731

    # ---- verifier sheet: 20 claims, spread over where the two models agree and where they do not.
    # Only claims with short evidence are sampled, so this checks the common case, not the long ones. ----
    picks = (
        take(rng, [i for i in both if label("sonnet", i) == label("haiku", i) == "supported"], 5)
        + take(rng, [i for i in both if label("sonnet", i) == label("haiku", i) == "overstated"], 5)
        + take(rng, [i for i in both if label("sonnet", i) == "overstated" and not flagged(label("haiku", i))], 4)
        + take(rng, [i for i in both if label("haiku", i) == "overstated" and not flagged(label("sonnet", i))], 4)
        + take(rng, [i for i in both if "unsupported" in (label("sonnet", i), label("haiku", i))], 2)
    )
    rng.shuffle(picks)
    lines = ["# Verifier labels", "",
             "For each item, read the claim and the sentences from the comment. The sentences the claim cites are in bold. "
             "The others are neighbours, shown for context.", "",
             "Type one letter after `Label:`.", "",
             "- **S**: the bold sentences say what the claim says. A fair paraphrase is fine, and naming the rule or agency is fine.",
             "- **C**: the claim is right, but an essential part is only in a sentence that is not bold.",
             "- **O**: the claim says something the commenter did not say: a request, a reason, a number, or a clearly stronger position.",
             "- **N**: the commenter does not make this point at all.", ""]
    for number, claim_id in enumerate(picks, start=1):
        claim = claims[claim_id]
        docket = dockets[claim.docket_id]
        comment = docket.comment(claim.comment_id)
        lines += [f"## Item {number}", "", f"Rule: {docket.title}", "", f"**Claim:** {claim.text}", ""]
        previous = None
        for sentence in shown_sentences(comment, [claim]):
            if previous is not None and sentence.idx != previous + 1:
                lines += ["> ...", ">"]  # text left out between two stretches
            previous = sentence.idx
            text = " ".join(sentence.text.split())
            lines.append(f"> **[{sentence.idx}] {text}**" if sentence.idx in claim.sentence_ids else f"> [{sentence.idx}] {text}")
            lines.append(">")
        lines += ["", "Label: ", "", "---", ""]
    (OUT / "verifier_sheet.md").write_text("\n".join(lines), encoding="utf-8")
    verifier_key = [{"item": n, "claim_id": i, "sonnet": label("sonnet", i), "haiku": label("haiku", i)}
                    for n, i in enumerate(picks, start=1)]

    # ---- judge sheet: 15 pairs of a reference point and a claim ----
    references = {r["claim_id"]: ReferenceClaim(**r) for d in docket_ids for r in read_jsonl(Path("data/reference") / f"{d}.jsonl")}
    pairs = {"same": [], "related": [], "neither": []}
    for d in docket_ids:
        for match in read_jsonl(base / d / "matches.jsonl"):
            if not match["judged"]:
                continue
            for claim_id in dict.fromkeys(match["candidates"]):
                kind = "same" if claim_id in match["same"] else "related" if claim_id in match["related"] else "neither"
                pairs[kind].append((match["reference_id"], claim_id))
    chosen = [(kind, pair) for kind in pairs for pair in take(rng, pairs[kind], 5)]
    rng.shuffle(chosen)
    lines = ["# Match judge labels", "",
             "Each item has one point the agency says a commenter raised, and one claim extracted from the comments. "
             "Do they make the same point?", "",
             "Type one letter after `Label:`.", "",
             "- **S**: the same point. It may be worded differently, or be more specific or more general, but it is the same request, "
             "objection or statement of support, in the same direction.",
             "- **R**: related. Same topic or provision, but a different point, or the opposite position.",
             "- **N**: neither.", ""]
    for number, (_, (reference_id, claim_id)) in enumerate(chosen, start=1):
        reference = references[reference_id]
        lines += [f"## Item {number}", "", f"**Agency's point:** {reference.summary}", "",
                  f"> {' '.join(reference.text.split())[:900]}", "", f"**Claim:** {claims[claim_id].text}", "", "Label: ", "", "---", ""]
    (OUT / "judge_sheet.md").write_text("\n".join(lines), encoding="utf-8")
    judge_key = [{"item": n, "reference_id": pair[0], "claim_id": pair[1], "judge": kind}
                 for n, (kind, pair) in enumerate(chosen, start=1)]

    (OUT / "keys.json").write_text(json.dumps({"verifier": verifier_key, "judge": judge_key}, indent=1), encoding="utf-8")
    print(f"wrote {OUT}/verifier_sheet.md ({len(picks)} items) and {OUT}/judge_sheet.md ({len(chosen)} items)")
    print("The models' answers are in keys.json. Do not open it before labelling.")


def read_labels(path: Path, letters) -> dict[int, str]:
    labels, item = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        heading = re.match(r"^## Item (\d+)", line)
        if heading:
            item = int(heading.group(1))
        answer = re.match(r"^Label:\s*\**\s*([A-Za-z])", line)
        if answer and item is not None and answer.group(1).upper() in letters:
            labels[item] = letters[answer.group(1).upper()]
    return labels


def score():
    keys = json.loads((OUT / "keys.json").read_text(encoding="utf-8"))
    mine = read_labels(OUT / "verifier_sheet.md", VERIFIER_LETTERS)
    rows = [row for row in keys["verifier"] if row["item"] in mine]
    print(f"verifier: {len(rows)} of {len(keys['verifier'])} items labelled")
    if rows:
        print(f"  your labels: {dict(Counter(mine[row['item']] for row in rows))}")
        for name in ("sonnet", "haiku"):
            exact = sum(mine[row["item"]] == row[name] for row in rows)
            flag = sum(flagged(mine[row["item"]]) == flagged(row[name]) for row in rows)
            print(f"  {name:6} same label as you on {exact} of {len(rows)}; agrees on overstated-or-unsupported against the rest on {flag} of {len(rows)}")
        for row in rows:
            if not (mine[row["item"]] == row["sonnet"] == row["haiku"]):
                print(f"    item {row['item']:>2}: you {mine[row['item']]:11} sonnet {row['sonnet']:11} haiku {row['haiku']}")
    mine = read_labels(OUT / "judge_sheet.md", JUDGE_LETTERS)
    rows = [row for row in keys["judge"] if row["item"] in mine]
    print(f"\njudge: {len(rows)} of {len(keys['judge'])} items labelled")
    if rows:
        exact = sum(mine[row["item"]] == row["judge"] for row in rows)
        same = sum((mine[row["item"]] == "same") == (row["judge"] == "same") for row in rows)
        print(f"  same label as you on {exact} of {len(rows)}; agrees on same-against-not on {same} of {len(rows)}")
        for row in rows:
            if mine[row["item"]] != row["judge"]:
                print(f"    item {row['item']:>2}: you {mine[row['item']]:8} judge {row['judge']}")


# name -> (model, run at the model's default effort and thinking). Opus always runs at its defaults.
VARIANT_MODELS = {"haiku, low effort": ("haiku", False), "sonnet, low effort": ("sonnet", False),
                  "sonnet, default effort": ("sonnet", True), "opus": ("opus", True)}
VARIANT_PROMPTS = {"current prompt": "verifier", "gist prompt": "verifier_gist"}


def variants(base: Path, docket_ids, cache: str, discussed: set[int]):
    """Run verifier variants on the hand-labelled claims only, one claim per call, and compare each with the labels."""
    import asyncio

    from pca.llm import HAIKU, LLM, OPUS, SONNET
    from pca.store import Store

    models = {"haiku": HAIKU, "sonnet": SONNET, "opus": OPUS}
    keys = json.loads((OUT / "keys.json").read_text(encoding="utf-8"))["verifier"]
    mine = read_labels(OUT / "verifier_sheet.md", VERIFIER_LETTERS)
    rows = [row for row in keys if row["item"] in mine]
    if not rows:
        raise SystemExit("No labels found in verifier_sheet.md.")
    dockets = {d: load_labelled_docket(d) for d in docket_ids}
    claims = {c["claim_id"]: Claim(**c) for d in docket_ids for name in SOURCES for c in read_jsonl(base / d / f"{name}.jsonl")}

    prepared = {}
    for model_name, (model, defaults) in VARIANT_MODELS.items():
        for prompt_name, prompt in VARIANT_PROMPTS.items():
            pairs = []
            for row in rows:
                claim = claims[row["claim_id"]]
                docket = dockets[claim.docket_id]
                request = verifier.build_request(docket.comment(claim.comment_id), [claim], models[model],
                                                 verifier.rule_name(docket), prompt, defaults)
                pairs.append((request, [claim]))
            prepared[(model_name, prompt_name)] = pairs
    from pca.budgets import BUDGETS
    llm = LLM(Store(cache), bucket="development", budget_usd=BUDGETS["development"])
    everything = [request for pairs in prepared.values() for request, _ in pairs]
    print(f"{len(everything)} calls on {len(rows)} labelled claims, projected ${llm.projected_cost(everything, batch=False):.2f} (live)")
    results = asyncio.run(llm.call_many(everything))

    human_flags = sum(flagged(mine[row["item"]]) for row in rows)
    alone = [row for row in rows if row["item"] not in discussed]
    print(f"\nyour labels: {dict(Counter(mine[row['item']] for row in rows))}; you flagged {human_flags} of {len(rows)} "
          f"as overstated or unsupported")
    print(f"{'model':24} {'prompt':15} {'same label':>11} {'same flag':>10} {'flags':>6} {'false flags':>12} {'missed':>7} "
          f"| {'same flag, the ' + str(len(alone)) + ' you labelled alone':>36}")
    for (model_name, prompt_name), pairs in prepared.items():
        verdicts = verifier.collect(pairs, results).verdicts
        got = {row["item"]: verdicts[row["claim_id"]].label for row in rows if row["claim_id"] in verdicts}
        judged = [row for row in rows if row["item"] in got]
        exact = sum(got[r["item"]] == mine[r["item"]] for r in judged)
        same = sum(flagged(got[r["item"]]) == flagged(mine[r["item"]]) for r in judged)
        flags = sum(flagged(got[r["item"]]) for r in judged)
        false = sum(flagged(got[r["item"]]) and not flagged(mine[r["item"]]) for r in judged)
        missed = sum(flagged(mine[r["item"]]) and not flagged(got[r["item"]]) for r in judged)
        same_alone = sum(flagged(got[r["item"]]) == flagged(mine[r["item"]]) for r in judged if r["item"] not in discussed)
        print(f"{model_name:24} {prompt_name:15} {exact:>8}/{len(judged):<2} {same:>7}/{len(judged):<2} {flags:>6} {false:>12} {missed:>7} "
              f"| {same_alone:>33}/{len([r for r in judged if r['item'] not in discussed]):<2}")
    print("\nspend so far:")
    for line in llm.store.summary():
        if line["purpose"] == "verifier":
            print(f"  {line['model']:18} {line['mode']:8} calls={line['calls']:<5} ${line['cost_usd']:.4f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["make", "score", "variants"])
    parser.add_argument("--dockets", default="configs/dockets/dev_small.txt")
    parser.add_argument("--runs", default="data/runs")
    parser.add_argument("--cache", default=".cache/pca.db")
    parser.add_argument("--discussed", default="7,8,10,11,12,14,16,19",
                        help="verifier items talked through before labelling; scores are also shown without them")
    arguments = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    run_folder = Path(arguments.runs) / Path(arguments.dockets).stem
    docket_list = Path(arguments.dockets).read_text().split()
    if arguments.command == "make":
        if (OUT / "keys.json").exists() and read_labels(OUT / "verifier_sheet.md", VERIFIER_LETTERS):
            raise SystemExit(f"{OUT} already holds labels. Move the sheets away first if you really want new ones.")
        make(run_folder, docket_list)
    elif arguments.command == "score":
        score()
    else:
        variants(run_folder, docket_list, arguments.cache, {int(n) for n in arguments.discussed.split(",") if n.strip()})
