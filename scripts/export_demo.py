"""Copy the finished reports the demo shows into app/data/, with a manifest, and the parts of RESULTS.md it quotes.

Usage, from the project root:

    python scripts/export_demo.py                       # the five featured reports
    python scripts/export_demo.py featured/AMS-NOP-19-0106 ice/ICEB-2025-0001

Each item is <run name>/<docket>, a folder under data/runs/. Reader outputs (claims) are not copied: the viewer needs
only the reports, the arguments and the plan. Run it again after any report changes.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app"))

import viewer  # noqa: E402
from pca.steps.sampling import Plan  # noqa: E402

FEATURED = ["featured/FWS-R1-ES-2007-0024", "featured/APHIS-2020-0101", "featured/AMS-NOP-19-0106",
            "featured/EPA-HQ-OAR-2022-0430", "ice/ICEB-2025-0001"]
FILES = ["report_selective.md", "report_selective_open.md", "report_selective.json", "report_selective_open.json",
         "report_arguments.md", "report_agency.md", "arguments.jsonl", "plan.json", "sentiment.json"]
# the parts of RESULTS.md shown on the "How well it works" page, in order
RESULTS_SECTIONS = ["## 1. Headline", "### 3.1 Headline comparison", "### 3.5 Are the claims faithful?",
                    "## 4. Grouping claims", "### 6.2 Checked at full scale", "## 7. Cost", "## 10. Limits"]


def fact(report: str, name: str) -> str:
    match = re.search(rf"^\| {re.escape(name)} \| (.*) \|$", report, re.M)
    return match.group(1).strip() if match else ""


def section(markdown: str, heading: str) -> str:
    """A section of a markdown file: from its heading to the next heading of the same or a higher level."""
    start = markdown.find("\n" + heading + "\n")
    if start < 0:
        raise SystemExit(f"RESULTS.md has no section '{heading}'")
    level = len(heading) - len(heading.lstrip("#"))
    rest = markdown[start + 1:]
    following = re.search(rf"(?m)^#{{1,{level}}} ", rest[len(heading):])
    return rest[:len(heading) + following.start()] if following else rest


def export(item: str, runs: Path, out: Path) -> dict:
    run, docket_id = item.split("/")
    source = runs / run / docket_id
    if not (source / "report_selective.md").exists() and not (source / "report_selective_open.md").exists():
        raise SystemExit(f"{source} has no report")
    target = out / docket_id
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name in FILES:
        if (source / name).exists():
            shutil.copy2(source / name, target / name)
    finished = (source / "report_selective.md").read_text(encoding="utf-8") if (source / "report_selective.md").exists() else ""
    opened = (source / "report_selective_open.md").read_text(encoding="utf-8") if (source / "report_selective_open.md").exists() else ""
    main = finished or opened
    plan = Plan.load(source / "plan.json") if (source / "plan.json").exists() else None
    mood = json.loads((source / "sentiment.json").read_text(encoding="utf-8")) if (source / "sentiment.json").exists() else {}
    return {
        "docket_id": docket_id,
        "title": viewer.split_title(main)[0],
        "comments": fact(main, "Comments in the docket"),
        "arguments": fact(main, "Arguments, and points made for them"),
        "sampled": bool(plan and plan.sampled),
        "read": plan.describe() if plan else "",
        "sentiment": mood.get("sentiment") or "",
        "stance_counts": mood.get("stance_counts") or fact(main, "Comments by main stance"),
        "finished": bool(finished and "## What the agency answered" in finished),
        "has_open": bool(opened),
        "words": len(finished.split()) if finished else None,
        "words_open": len(opened.split()) if opened else None,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("items", nargs="*", default=FEATURED, help="<run name>/<docket>; default: the featured reports")
    parser.add_argument("--runs", default=str(ROOT / "data" / "runs"))
    parser.add_argument("--out", default=str(ROOT / "app" / "data"))
    args = parser.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    entries = [export(item, Path(args.runs), out) for item in args.items]
    (out / "manifest.json").write_text(json.dumps(entries, indent=1), encoding="utf-8")
    results = (ROOT / "RESULTS.md").read_text(encoding="utf-8")
    shown = "\n\n".join(section(results, h).strip() for h in RESULTS_SECTIONS)
    shown = re.sub(r"(?m)^(#+) [0-9.]+ ", r"\1 ", shown)                       # "## 1. Headline" -> "## Headline"
    shown = re.sub(r",? estimated from the rates in section \d+", ", estimated from the rates under Cost below", shown)
    shown = re.sub(r" \((?:RESULTS\.md, )?sections? [\d.]+(?: and \d+)?\)", "", shown)  # "(section 6.3)"
    (out / "results.md").write_text(shown + "\n", encoding="utf-8")
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    for entry in entries:
        print(f"{entry['docket_id']:24} {entry['comments']:>7} comments  {'sampled' if entry['sampled'] else 'read in full':12} "
              f"{entry['sentiment']:10} finished: {entry['words'] or '-':>5} words  open: {entry['words_open'] or '-':>5} words")
    print(f"wrote {len(entries)} dockets and results.md to {out} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
