"""How many distinct texts are in a docket, and what reading only those would cost.

Large dockets are often mostly form letters: many people send the same text, sometimes with their
name or a sentence of their own added. Reading each distinct text once and counting its copies is
the only way such a docket fits the budget. This script measures how much that would save. It calls
no model.

Two levels:
- identical: the same text after lowercasing and collapsing spaces and punctuation.
- near-identical: texts that share at least --similar of their five-word phrases (Jaccard similarity,
  found with MinHash), such as one letter with different names or a line added.

Usage, from the project root (download the docket first, for example with scripts/run_docket.py --dry-run):

    python scripts/count_distinct.py ICEB-2026-0100
    python scripts/count_distinct.py ICEB-2026-0100 ICEB-2025-0001 --similar 0.8
"""
import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pca.data.assemble import load_labelled_docket  # noqa: E402
from pca.llm import HAIKU, SONNET, Request  # noqa: E402
from pca.steps import reader  # noqa: E402
from pca.steps.forms import near_groups, words  # noqa: E402


def reading_cost(docket, comment_ids: set[str], batch: bool) -> float:
    """Projected cost of both readers on these comments only, from the same requests the pipeline builds."""
    subset = docket.model_copy(update={"comments": [c for c in docket.comments if c.comment_id in comment_ids]})
    requests: list[Request] = []
    for model in (HAIKU, SONNET):
        requests += reader.flatten(reader.build_requests(subset, model))
    return sum(r.projected_cost(batch=batch) for r in requests)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dockets", nargs="+")
    parser.add_argument("--similar", type=float, default=0.8, help="Jaccard similarity of five-word phrases for near-identical")
    parser.add_argument("--show", type=int, default=8, help="how many of the largest groups to list")
    args = parser.parse_args()

    for d in args.dockets:
        docket = load_labelled_docket(d)
        comments = docket.comments
        if not comments:
            print(f"{d}: no comments on disk. Download it first.")
            continue
        texts = [c.text for c in comments]
        exact = Counter(" ".join(words(t)) for t in texts)
        groups = near_groups(texts, args.similar)
        members: dict[int, list[int]] = defaultdict(list)
        for i in range(len(comments)):
            members[groups.find(i)].append(i)
        ordered = sorted(members.values(), key=len, reverse=True)
        keep = {comments[group[0]].comment_id for group in ordered}  # one comment read per group
        in_groups = sum(len(g) for g in ordered if len(g) > 1)

        print(f"\n{d}: {docket.title or ''}")
        print(f"  comments on disk: {len(comments)}, plus {len(docket.unreadable_comments)} with no readable text")
        print(f"  distinct after normalising spaces and case: {len(exact)}")
        print(f"  groups of near-identical texts (similarity {args.similar}): {len(ordered)}, "
              f"of which {sum(len(g) > 1 for g in ordered)} have copies ({in_groups} comments are in them)")
        print(f"  reading cost, every comment:        ${reading_cost(docket, {c.comment_id for c in comments}, True):7.2f} batch, "
              f"${reading_cost(docket, {c.comment_id for c in comments}, False):7.2f} live")
        print(f"  reading cost, one text per group:   ${reading_cost(docket, keep, True):7.2f} batch, "
              f"${reading_cost(docket, keep, False):7.2f} live")
        print(f"  largest groups (comments, first words of one of them):")
        for group in ordered[:args.show]:
            sample = " ".join(comments[group[0]].text.split())[:110]
            print(f"    {len(group):6}  {sample}")


if __name__ == "__main__":
    main()
