"""Text cleaning and sentence splitting.

Sentences are the unit every later step cites. The splitter is deterministic
and its spans tile the text exactly: joining text[s.start:s.end] for all
sentences reproduces the input. A wrong split only makes a citable unit a
little larger or smaller, so the rules favor stability over linguistic polish.
"""
from __future__ import annotations

import html
import re
import unicodedata

from pca.schemas import Sentence

CHARS_PER_TOKEN = 4  # rough estimate, used for caps and budgeting only
MAX_SENTENCE_CHARS = 500
MIN_SENTENCE_CHARS = 15
PARAGRAPH_BREAK = "\n\n"

# Words that end in a period without ending a sentence. Compared lowercase,
# with any trailing period removed.
ABBREVIATIONS = frozenset(
    """
    u.s u.s.c c.f.r u.k d.c e.g i.e cf vs v no nos sec secs para paras fig figs vol vols
    inc corp co ltd bros mr mrs ms dr prof hon rev st jr sr gen col lt sgt capt
    et al fed reg op cit id art arts ch pt pts subpt app dept gov sen rep approx est
    jan feb mar apr jun jul aug sep sept oct nov dec ave blvd rd ste p pp ed eds
    """.split()
)

_REAL_TAG = re.compile(
    r"</?(?:a|abbr|b|body|br|div|em|font|h[1-6]|head|hr|html|i|li|ol|p|pre|span|strong|sub|sup|"
    r"table|tbody|td|th|thead|title|tr|u|ul)\b[^>]*>",
    re.IGNORECASE,
)
_HEAD_BLOCK = re.compile(r"<head\b.*?</head>", re.IGNORECASE | re.DOTALL)
_BLOCK_TAG = re.compile(r"<(?:br|/p|/div|/li|/tr|/h[1-6])\b[^>]*>", re.IGNORECASE)
_PAGE_MARK = re.compile(r"\n\s*\n\[\[Page [^\]]+\]\]\n\s*\n")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")
_BOUNDARY = re.compile(r"([.!?]+)([\"'”’)\]]*)(\s+)")
_SENTENCE_START = re.compile(r"[A-Z0-9\"'“‘(\[§*•]")


def approx_tokens(text_or_chars: str | int) -> int:
    chars = text_or_chars if isinstance(text_or_chars, int) else len(text_or_chars)
    return (chars + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def _base_clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x0c", PARAGRAPH_BREAK)
    text = text.replace(" ", " ").replace("\t", "    ")
    return _CONTROL.sub("", text)


def unwrap_lines(text: str) -> str:
    """Join hard-wrapped lines into paragraphs separated by one blank line.

    A new paragraph starts after a blank line or at an indented line, which is
    how Federal Register text and most PDF extractions mark paragraphs.
    """
    paragraphs: list[str] = []
    current: list[str] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if current and line[:2].isspace():
            paragraphs.append(" ".join(current))
            current = []
        current.append(stripped)
    if current:
        paragraphs.append(" ".join(current))
    return PARAGRAPH_BREAK.join(re.sub(r" {2,}", " ", p) for p in paragraphs)


def clean_typed_comment(raw: str | None) -> str:
    """Clean the comment box text from Regulations.gov (light HTML, entities)."""
    if not raw:
        return ""
    text = _BLOCK_TAG.sub("\n", raw)
    text = _REAL_TAG.sub("", text)
    return unwrap_lines(_base_clean(html.unescape(text)))


def clean_extracted_text(raw: str | None) -> str:
    """Clean text extracted from a PDF attachment."""
    return unwrap_lines(_base_clean(raw or ""))


def clean_federal_register_html(raw: str | None) -> str:
    """Clean a rule document's content.htm (preformatted Federal Register text)."""
    if not raw:
        return ""
    text = _HEAD_BLOCK.sub("", raw)
    text = re.sub(r"<bullet>", "* ", text, flags=re.IGNORECASE)
    text = _REAL_TAG.sub("", text)
    text = _base_clean(html.unescape(text))
    text = _PAGE_MARK.sub("\n", text)  # page markers interrupt sentences mid-line
    return unwrap_lines(text)


def _is_boundary(paragraph: str, match: re.Match) -> bool:
    following = paragraph[match.end():match.end() + 1]
    if not following or not _SENTENCE_START.match(following):
        return False
    if match.group(1) != ".":
        return True
    before = paragraph[:match.start()]
    word = before.split()[-1] if before.split() else ""
    word = word.lstrip("([\"'“‘")
    lowered = word.lower().rstrip(".")
    if lowered in ABBREVIATIONS:
        return False
    if len(word) == 1 and word.isalpha() and word.isupper():
        return False  # an initial, as in "J. Smith"
    if word.isdigit() and len(word) <= 3 and not before[: -len(word)].strip():
        return False  # a list marker such as "1." at the start of a paragraph
    return True


def _split_long(start: int, end: int, text: str) -> list[tuple[int, int]]:
    spans = []
    while end - start > MAX_SENTENCE_CHARS:
        window = text[start:start + MAX_SENTENCE_CHARS]
        cut = max(window.rfind("; "), window.rfind(": "))
        if cut < MAX_SENTENCE_CHARS // 3:
            cut = window.rfind(", ")
        if cut < MAX_SENTENCE_CHARS // 3:
            cut = window.rfind(" ")
        cut = cut + 1 if cut > 0 else MAX_SENTENCE_CHARS - 1
        while cut < len(window) and window[cut] == " ":
            cut += 1
        spans.append((start, start + cut))
        start += cut
    spans.append((start, end))
    return spans


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    """Spans of paragraphs, each including the break that follows it."""
    spans, start = [], 0
    for match in re.finditer(r"\n{2,}", text):
        spans.append((start, match.end()))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """Character spans that tile the text, one per sentence."""
    spans: list[tuple[int, int]] = []
    for par_start, par_end in _paragraph_spans(text):
        paragraph = text[par_start:par_end]
        cuts = [m.end() for m in _BOUNDARY.finditer(paragraph) if _is_boundary(paragraph, m)]
        pieces, start = [], 0
        for cut in cuts + [len(paragraph)]:
            if cut > start:
                pieces.append((start, cut))
                start = cut
        merged: list[tuple[int, int]] = []
        for piece in pieces:  # fold fragments into a neighbor so tiny units do not appear
            if merged and len(paragraph[merged[-1][0]:merged[-1][1]].strip()) < MIN_SENTENCE_CHARS:
                merged[-1] = (merged[-1][0], piece[1])
            else:
                merged.append(piece)
        if len(merged) > 1 and len(paragraph[merged[-1][0]:merged[-1][1]].strip()) < MIN_SENTENCE_CHARS:
            last = merged.pop()
            merged[-1] = (merged[-1][0], last[1])
        for start, end in merged:
            for a, b in _split_long(start, end, paragraph):
                spans.append((par_start + a, par_start + b))
    # Fold tiny paragraphs (table cells, one-word headings) into the unit that follows,
    # so a pasted table does not become thousands of citable units.
    folded: list[tuple[int, int]] = []
    for start, end in spans:
        if (
            folded
            and len(text[folded[-1][0]:folded[-1][1]].strip()) < MIN_SENTENCE_CHARS
            and end - folded[-1][0] <= MAX_SENTENCE_CHARS
        ):
            folded[-1] = (folded[-1][0], end)
        else:
            folded.append((start, end))
    return folded


def split_sentences(text: str) -> list[Sentence]:
    """Split text into numbered sentences. Numbering starts at 1."""
    return [
        Sentence(idx=number, start=start, end=end, text=" ".join(text[start:end].split()))
        for number, (start, end) in enumerate(sentence_spans(text), start=1)
    ]


def cap_sentences(sentences: list[Sentence], max_tokens: int | None) -> list[Sentence]:
    """Keep leading sentences that fit within max_tokens. Always keeps at least one."""
    if max_tokens is None or not sentences:
        return sentences
    limit = max_tokens * CHARS_PER_TOKEN
    kept = [s for s in sentences if s.end <= limit]
    return kept or sentences[:1]
