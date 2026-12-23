"""Split Markdown documentation and resolved exceptions into searchable chunks (Modules 20-23)."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from recon_ml.llm.guardrails import redact_pii

APP_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DOCS_DIR = APP_ROOT / "docs"
RESOLVED_EXCEPTION_STATUSES = frozenset({"resolved", "dismissed"})


@dataclass(frozen=True)
class Chunk:
    id: str
    doc: str
    text: str


def _doc_key(path: Path, folder: Path) -> str:
    """Return a backward-compatible, regex-safe doc key for top-level and nested docs."""
    return path.relative_to(folder).with_suffix("").as_posix().replace("/", "-")


def _iter_markdown_files(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(folder.rglob("*.md"), key=lambda p: p.relative_to(folder).as_posix())


def load_docs(folder: Path = DEFAULT_DOCS_DIR) -> dict[str, str]:
    return {_doc_key(p, folder): p.read_text(encoding="utf-8") for p in _iter_markdown_files(folder)}


def _normalize_line(line: str) -> str:
    """Turn Markdown table rows into readable `Key: Value.` sentences for clean retrieval."""
    stripped = line.strip()
    if not stripped:
        return ""
    if stripped.startswith("|") and stripped.endswith("|"):
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
            return ""
        if len(cells) >= 2:
            joined = f"{cells[0]}: " + "; ".join(c for c in cells[1:] if c)
            return joined if joined.endswith((".", "!", "?")) else joined + "."
    return stripped


def chunk_markdown(doc: str, text: str, max_words: int = 80, overlap: int = 15) -> list[Chunk]:
    lines = text.strip().splitlines()
    if not lines:
        return []
    has_title = lines[0].startswith("# ")
    title = (lines[0].removeprefix("# ").strip() or doc) if has_title else doc
    rest = "\n".join(lines[1:]) if has_title else "\n".join(lines)
    sections = re.split(r"(?m)^## ", rest)
    step = max(1, max_words - overlap)
    chunks: list[Chunk] = []
    n = 1

    for idx, section in enumerate(sections):
        sec_lines = section.strip().splitlines()
        if not sec_lines:
            continue
        if idx == 0 and not rest.lstrip().startswith("## "):
            heading = "Overview"
            body_lines = sec_lines
        else:
            heading = sec_lines[0].strip()
            body_lines = sec_lines[1:]
        cleaned_lines = [_normalize_line(line) for line in body_lines]
        body_words = " ".join(part for part in cleaned_lines if part).split()
        if not body_words:
            continue
        start = 0
        while start < len(body_words):
            window = " ".join(body_words[start:start + max_words])
            chunks.append(Chunk(id=f"{doc}#{n}", doc=doc, text=f"{title} - {heading}: {window}"))
            n += 1
            if start + max_words >= len(body_words):
                break
            start += step
    return chunks


def build_chunks(folder: Path = DEFAULT_DOCS_DIR) -> list[Chunk]:
    return [c for doc, text in load_docs(folder).items() for c in chunk_markdown(doc, text)]


def build_exception_chunks(rows: Iterable[Mapping[str, Any]]) -> list[Chunk]:
    """Turn resolved/dismissed exceptions into PII-redacted searchable chunks (`exc#<id>`)."""
    chunks: list[Chunk] = []
    for row in rows:
        status = row.get("status")
        if status is not None and str(status).strip().lower() not in RESOLVED_EXCEPTION_STATUSES:
            continue
        exc_id = row.get("exception_id")
        if exc_id is None or str(exc_id).strip() == "":
            continue

        category = str(row.get("category") or "unknown").strip()
        detail = str(row.get("detail") or "").strip()
        note = str(row.get("resolution_note") or "").strip()
        if not detail and not note:
            continue

        parts = [f"Resolved Exception #{exc_id} ({category})"]
        invoice_id = row.get("invoice_id")
        payment_id = row.get("payment_id")
        if invoice_id:
            parts.append(f"Invoice: {invoice_id}")
        if payment_id:
            parts.append(f"Payment: {payment_id}")
        if detail:
            parts.append(f"Detail: {detail}")
        if note:
            parts.append(f"Resolution: {note}")

        clean_text, _redacted = redact_pii(" | ".join(parts))
        chunks.append(Chunk(id=f"exc#{exc_id}", doc="exc", text=clean_text))
    return chunks


def docs_fingerprint(folder: Path = DEFAULT_DOCS_DIR) -> tuple[tuple[str, int, int], ...]:
    entries = []
    for p in _iter_markdown_files(folder):
        st = p.stat()
        entries.append((p.relative_to(folder).as_posix(), st.st_mtime_ns, st.st_size))
    return tuple(entries)
