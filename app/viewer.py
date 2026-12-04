"""Reading and preparing the demo's report files. Pure functions, so they can be tested without Streamlit.

The report files are written by scripts/run_report.py and copied into app/data/ by scripts/export_demo.py. Their text
includes commenters' own words (quotes, and statements that restate what comments said), so everything shown goes
through safe(): no raw HTML (Streamlit's default, never switched off), no clickable links or images from the text
(markdown links, and bare web and email addresses, which Streamlit would otherwise make clickable), and no "$" read as
the start of a formula.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"

# what each report file is called in the app, for the links between them
_FILES = {
    "report_arguments.md": "the All arguments tab",
    "report_arguments_open.md": "the All arguments tab",
    "report_agency.md": "the list of every matched answer at the end of this tab",
}
_LINK = re.compile(r"(!?)\[([^\]\n]*)\]\(([^)\n]*)\)")
# web and email addresses, which Streamlit's markdown turns into links even with HTML off
_ADDRESS = re.compile(r"(?:https?://|ftp://|www\.)[^\s<>`\[\]()]+|[\w.%+-]+@[\w-]+(?:\.[\w-]+)+")
_CODE = re.compile(r"(`[^`\n]*`)")
_ARGUMENT_HEAD = re.compile(r"^## (A\d+)\. (.*)$", re.M)
_STANCE_LINE = re.compile(r"^\*(support|oppose|modify|unclear);", re.M)


def manifest(root: Path = DATA) -> list[dict]:
    path = root / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def read(docket_id: str, name: str, root: Path = DATA) -> str | None:
    path = root / docket_id / name
    return path.read_text(encoding="utf-8") if path.exists() else None


def read_json(docket_id: str, name: str, root: Path = DATA):
    text = read(docket_id, name, root)
    return json.loads(text) if text is not None else None


def safe(markdown: str) -> str:
    """Markdown that is safe to show. Links between report files become plain words; any other link or image in the
    text is shown as plain text, so a comment cannot plant a clickable link or load an image; "$" is escaped."""
    def unlink(match: re.Match) -> str:
        bang, label, target = match.groups()
        if target in _FILES:
            return _FILES[target]
        if bang:
            return f"[image: {label}]"
        return label if label == target else f"{label} ({target})"

    def plain(match: re.Match) -> str:
        address = match.group(0)
        tail = len(address) - len(address.rstrip('.,;:!?"\''))  # sentence punctuation stays outside
        return f"`{address[:len(address) - tail]}`{address[len(address) - tail:]}" if tail else f"`{address}`"

    text = _ADDRESS.sub(plain, _LINK.sub(unlink, markdown.replace("`", "'")))
    # "$" escaped outside code spans; inside one, a backslash would show
    return "".join(part if part.startswith("`") else part.replace("$", "\\$") for part in _CODE.split(text))


def split_agency(report: str) -> tuple[str, str]:
    """A finished-rule report cut into the summary and its "What the agency answered" section ("" if it has none)."""
    marker = "\n## What the agency answered"
    at = report.find(marker)
    return (report, "") if at < 0 else (report[:at], report[at + 1:])


def split_title(report: str) -> tuple[str, str]:
    """The report's first heading, without its "# ... : " prefix, and the rest."""
    first, _, rest = report.partition("\n")
    return first.lstrip("# ").split(": ", 1)[-1].replace("*", "").strip(), rest


def split_intro(summary: str) -> tuple[str, str]:
    """A report's opening (the note on how to read it and the facts table) and the rest, from the sentiment or
    "At a glance" on."""
    for marker in ("\n## Overall sentiment", "\n## At a glance"):
        at = summary.find(marker)
        if at >= 0:
            return summary[:at].strip(), summary[at + 1:]
    return "", summary


def facts(report: str) -> str:
    """The facts table at the top of a report."""
    lines = report.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("| | |")), None)
    if start is None:
        return ""
    end = start
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    return "\n".join(lines[start:end])


@dataclass
class Block:
    label: str     # "A3", or "" for a block that is not an argument
    title: str
    stance: str    # support, oppose, modify, unclear, or ""
    text: str      # the whole block, heading included


def blocks(markdown: str) -> list[Block]:
    """A file of arguments (report_arguments.md or report_agency.md) cut at each "## " heading, the intro left out."""
    parts = re.split(r"(?m)^(?=## )", markdown)
    out = []
    for part in parts[1:]:
        head = _ARGUMENT_HEAD.match(part)
        stance = _STANCE_LINE.search(part)
        if head:
            out.append(Block(head.group(1), head.group(2).strip(), stance.group(1) if stance else "", part.strip()))
        else:
            out.append(Block("", part.splitlines()[0].lstrip("# ").strip(), "", part.strip()))
    return out


def find(found: list[Block], query: str = "", stance: str = "") -> list[Block]:
    """The blocks whose text contains every word of query (any case), with the given stance if one is given."""
    words = query.lower().split()
    return [b for b in found if (not stance or b.stance == stance) and all(w in b.text.lower() for w in words)]


def trim(text: str, query: str = "", limit: int = 60) -> str:
    """A block with at most limit of its list items ("- " lines), the rest counted in a closing line. With a query, the
    items that contain every word of it come first, so a search still shows what it found inside a large block. ICE's
    largest argument has 732 points and its unplaced claims number 4,142, too many to send to a page at once."""
    lines = text.split("\n")
    items = [i for i, line in enumerate(lines) if line.startswith("- ")]
    if len(items) <= limit or items[-1] - items[0] + 1 != len(items):  # short, or not one run of items: as it is
        return text
    words = query.lower().split()
    run = lines[items[0]:items[-1] + 1]
    matching = [line for line in run if words and all(w in line.lower() for w in words)]
    ordered = matching + [line for line in run if line not in matching]
    hidden = len(run) - limit
    note = f"*{hidden:,} more not shown here" + (", none of them matching the search*" if words and len(matching) <= limit else "*")
    return "\n".join(lines[:items[0]] + ordered[:limit] + ["", note] + lines[items[-1] + 1:])


def page(items: list, number: int, size: int = 20) -> list:
    """Items on page number (from 1)."""
    start = (max(number, 1) - 1) * size
    return items[start:start + size]


def pages(items: list, size: int = 20) -> int:
    return max(1, -(-len(items) // size))
