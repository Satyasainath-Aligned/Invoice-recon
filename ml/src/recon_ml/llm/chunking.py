"""Split Markdown documentation into title-prefixed, overlapping chunks (Module 20)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DOCS_DIR = APP_ROOT / "docs"


@dataclass(frozen=True)
class Chunk:
    id: str
    doc: str
    text: str


def load_docs(folder: Path = DEFAULT_DOCS_DIR) -> dict[str, str]:
    if not folder.exists():
        return {}
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.md"))}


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


def docs_fingerprint(folder: Path = DEFAULT_DOCS_DIR) -> tuple[tuple[str, int, int], ...]:
    if not folder.exists():
        return ()
    entries = []
    for p in sorted(folder.glob("*.md")):
        st = p.stat()
        entries.append((p.name, st.st_mtime_ns, st.st_size))
    return tuple(entries)
