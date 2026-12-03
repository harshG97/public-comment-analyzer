"""Read dockets from a local copy of the public Mirrulations bucket, and fetch them.

Bucket layout (confirmed 2 December 2026):
  raw-data/<agency>/<docket>/text-<docket>/comments/<comment_id>.json
  raw-data/<agency>/<docket>/text-<docket>/documents/<document_id>.json
  raw-data/<agency>/<docket>/text-<docket>/documents/<document_id>_content.htm
  raw-data/<agency>/<docket>/text-<docket>/docket/<docket>.json
  derived-data/<agency>/<docket>/mirrulations/extracted_txt/comments_extracted_text/<tool>/
      <comment_id>_attachment_<n>_extracted.txt
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from pca.schemas import AttachmentInfo, Comment, Docket, RuleDocument, Segment
from pca.text import (
    CHARS_PER_TOKEN,
    PARAGRAPH_BREAK,
    cap_sentences,
    clean_extracted_text,
    clean_federal_register_html,
    clean_typed_comment,
    split_sentences,
)

BUCKET = "mirrulations"
MAX_FILE_BYTES = 20_000_000
EXTRACTORS = ("pdfminer", "pypdf")  # in order of preference
DEFAULT_MAX_TOKENS = 8000
# A comment longer than this has its attachments read in order of importance,
# so that a cap cuts exhibits and not the commenter's own letter.
PRIORITY_CHARS = 32_000
_EXHIBIT = re.compile(r"^\W*(ex|exh|exhibit|exhibits|appendix|appendices|annex|enclosure)\b", re.IGNORECASE)
_OWN_DOCUMENT = re.compile(r"comment|letter", re.IGNORECASE)
_ATTACHMENT_NAME = re.compile(r"^(?P<comment>.+)_attachment_(?P<number>\d+)_extracted\.txt$")
_NATURAL = re.compile(r"(\d+)")


def agency_of(docket_id: str) -> str:
    return docket_id.split("-")[0]


def attachment_rank(title: str | None) -> int:
    """0 for the commenter's own letter, 2 for a labelled exhibit, 1 for anything else. Judged from the title."""
    title = title or ""
    if _EXHIBIT.match(title):
        return 2
    return 0 if _OWN_DOCUMENT.search(title) else 1


def _natural_key(value: str):
    return [int(part) if part.isdigit() else part for part in _NATURAL.split(value)]


def _read_json(path: Path) -> dict:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _attributes(record: dict) -> dict:
    data = record.get("data")
    if isinstance(data, dict) and isinstance(data.get("attributes"), dict):
        return data["attributes"]
    return {}


def _read_head(path: Path, max_bytes: int) -> tuple[str, bool]:
    """Read at most max_bytes of a text file. Returns the text and whether it was cut."""
    size = path.stat().st_size
    with open(path, "rb") as handle:
        raw = handle.read(max_bytes)
    text = raw.decode("utf-8", errors="replace")
    if size > max_bytes:
        text = text[: text.rfind("\n") + 1] or text  # drop the partial last line
    return text, size > max_bytes


class MirrulationsStore:
    def __init__(self, root: str | Path = "data/mirrulations"):
        self.root = Path(root)

    # ---- paths ----
    def text_dir(self, docket_id: str) -> Path:
        return self.root / f"raw-data/{agency_of(docket_id)}/{docket_id}/text-{docket_id}"

    def derived_dir(self, docket_id: str) -> Path:
        return self.root / f"derived-data/{agency_of(docket_id)}/{docket_id}"

    def has_docket(self, docket_id: str) -> bool:
        return (self.text_dir(docket_id) / "comments").is_dir()

    # ---- download ----
    def fetch_docket(self, docket_id: str, client=None) -> int:
        """Download a docket's text and extracted-attachment files. Returns files fetched.

        Needs no AWS account. Files already present with the same size are skipped.
        """
        if client is None:
            import boto3
            from botocore import UNSIGNED
            from botocore.config import Config

            client = boto3.client("s3", region_name="us-east-1", config=Config(signature_version=UNSIGNED))
        agency, fetched = agency_of(docket_id), 0
        prefixes = [
            f"raw-data/{agency}/{docket_id}/text-{docket_id}/",
            f"derived-data/{agency}/{docket_id}/",
        ]
        paginator = client.get_paginator("list_objects_v2")
        for prefix in prefixes:
            for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix):
                for item in page.get("Contents", []):
                    if item["Size"] > MAX_FILE_BYTES or item["Key"].endswith("/"):
                        continue
                    target = self.root / item["Key"]
                    if target.exists() and target.stat().st_size == item["Size"]:
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    client.download_file(BUCKET, item["Key"], str(target))
                    fetched += 1
        return fetched

    # ---- loading ----
    def _attachment_index(self, docket_id: str) -> dict[str, dict[int, Path]]:
        """comment_id -> {attachment number: extracted text file}."""
        index: dict[str, dict[int, Path]] = {}
        base = self.derived_dir(docket_id) / "mirrulations/extracted_txt/comments_extracted_text"
        for tool in EXTRACTORS:
            folder = base / tool
            if not folder.is_dir():
                continue
            for path in folder.glob("*_extracted.txt"):
                match = _ATTACHMENT_NAME.match(path.name)
                if match:
                    index.setdefault(match["comment"], {}).setdefault(int(match["number"]), path)
        return index

    def _load_comment(self, path: Path, docket_id: str, attachment_files: dict[int, Path],
                      max_tokens: int | None) -> Comment | None:
        record = _read_json(path)
        attrs = _attributes(record)
        comment_id = (record.get("data") or {}).get("id") or path.stem
        budget = (max_tokens or 10**9) * CHARS_PER_TOKEN
        read_bytes = min(budget * 3, MAX_FILE_BYTES)  # headroom for multi-byte text and cleaning

        titles = {}
        for item in record.get("included") or []:
            if isinstance(item, dict) and item.get("type") == "attachments":
                item_attrs = item.get("attributes") or {}
                if isinstance(item_attrs.get("docOrder"), int):
                    titles[item_attrs["docOrder"]] = item_attrs.get("title")

        parts: list[tuple[str, str, str]] = []  # kind, name, text
        typed = clean_typed_comment(attrs.get("comment"))
        if typed:
            parts.append(("typed", "comment", typed))
        attachments: list[AttachmentInfo] = []
        full_chars, cut_on_read = len(typed), False
        numbers = sorted(set(titles) | set(attachment_files))
        if len(typed) + sum(f.stat().st_size for f in attachment_files.values()) > PRIORITY_CHARS:
            numbers.sort(key=lambda n: attachment_rank(titles.get(n)))  # stable: filing order within a rank
        for number in numbers:
            name = f"attachment_{number}"
            file = attachment_files.get(number)
            if file is None:
                attachments.append(AttachmentInfo(name=name, title=titles.get(number), status="no_text"))
                continue
            size = file.stat().st_size
            full_chars += size
            used = sum(len(text) for _, _, text in parts)
            if used >= budget:  # already past the cap: record it, do not read it
                attachments.append(AttachmentInfo(name=name, title=titles.get(number), chars=size))
                cut_on_read = True
                continue
            raw, was_cut = _read_head(file, read_bytes)
            cut_on_read = cut_on_read or was_cut
            text = clean_extracted_text(raw)
            status = "extracted" if text.strip() else "empty"
            attachments.append(AttachmentInfo(name=name, title=titles.get(number), chars=size, status=status))
            if text.strip():
                parts.append(("attachment", name, text))

        if not parts:
            return None
        attachments.sort(key=lambda a: _natural_key(a.name))
        text, segments = "", []
        for kind, name, part in parts:
            if text:
                text += PARAGRAPH_BREAK
            segments.append(Segment(kind=kind, name=name, start=len(text), end=len(text) + len(part)))
            text += part

        sentences = split_sentences(text)
        kept = cap_sentences(sentences, max_tokens)
        truncated = cut_on_read or len(kept) < len(sentences)
        if len(kept) < len(sentences):
            text = text[: kept[-1].end]
            segments = [
                Segment(kind=s.kind, name=s.name, start=s.start, end=min(s.end, len(text)))
                for s in segments if s.start < len(text)
            ]
        return Comment(
            comment_id=comment_id,
            docket_id=docket_id,
            title=attrs.get("title"),
            organization=attrs.get("organization") or attrs.get("govAgency"),
            comment_on=attrs.get("commentOnDocumentId"),
            text=text,
            sentences=kept,
            segments=segments,
            attachments=attachments,
            full_chars=max(full_chars, len(text)),
            truncated=truncated,
        )

    def _load_rules(self, docket_id: str) -> tuple[list[RuleDocument], list[RuleDocument]]:
        proposed, final = [], []
        folder = self.text_dir(docket_id) / "documents"
        for path in sorted(folder.glob("*.json"), key=lambda p: _natural_key(p.stem)):
            attrs = _attributes(_read_json(path))
            doc_type = (attrs.get("documentType") or "").strip()
            if doc_type not in ("Proposed Rule", "Rule"):
                continue
            # the mirror names the Federal Register text _content.htm in older dockets and _content.html in newer ones
            content = next((path.with_name(path.stem + "_content" + ext) for ext in (".htm", ".html")
                            if path.with_name(path.stem + "_content" + ext).exists()), None)
            text = ""
            if content is not None:
                text = clean_federal_register_html(content.read_text(encoding="utf-8", errors="replace"))
            document = RuleDocument(
                document_id=path.stem,
                docket_id=docket_id,
                doc_type=doc_type,
                subtype=attrs.get("subtype"),
                title=attrs.get("title"),
                posted_date=attrs.get("postedDate"),
                text=text,
                sentences=split_sentences(text),
            )
            (final if doc_type == "Rule" else proposed).append(document)
        return proposed, final

    def load_docket(self, docket_id: str, max_tokens_per_comment: int | None = DEFAULT_MAX_TOKENS,
                    load_rules: bool = True) -> Docket:
        if not self.has_docket(docket_id):
            raise FileNotFoundError(f"{docket_id} is not in {self.root}. Call fetch_docket first.")
        attachment_index = self._attachment_index(docket_id)
        comments, unreadable = [], []
        folder = self.text_dir(docket_id) / "comments"
        for path in sorted(folder.glob("*.json"), key=lambda p: _natural_key(p.stem)):
            comment = self._load_comment(path, docket_id, attachment_index.get(path.stem, {}), max_tokens_per_comment)
            if comment is None:
                unreadable.append(path.stem)
            else:
                comments.append(comment)
        proposed, final = self._load_rules(docket_id) if load_rules else ([], [])
        docket_attrs = _attributes(_read_json(self.text_dir(docket_id) / "docket" / f"{docket_id}.json"))
        return Docket(
            docket_id=docket_id,
            agency=agency_of(docket_id),
            title=docket_attrs.get("title"),
            comments=comments,
            proposed_rules=proposed,
            final_rules=final,
            unreadable_comments=unreadable,
        )
