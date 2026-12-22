"""Redacted JSONL tracing and prompt version loading for the ReconFlow assistant (Module 21)."""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_PROMPTS_DIR = APP_ROOT / "ml" / "prompts"
DEFAULT_TRACE_FILE = APP_ROOT / "logs" / "llm_traces.jsonl"


def _trace_path(path: Path | None = None) -> Path:
    if path is not None:
        return path
    configured = os.environ.get("LLM_TRACE_FILE", "").strip()
    return Path(configured) if configured else DEFAULT_TRACE_FILE


def _prompts_dir(folder: Path | None = None) -> Path:
    if folder is not None:
        return folder
    configured = os.environ.get("PROMPTS_DIR", "").strip()
    return Path(configured) if configured else DEFAULT_PROMPTS_DIR


def load_prompt(version: str | None = None, folder: Path | None = None) -> tuple[str, str, str]:
    """Load prompts/agent_<version>.txt and return (template, version, short_sha256)."""
    chosen = (version or os.environ.get("PROMPT_VERSION", "v1")).strip() or "v1"
    path = _prompts_dir(folder) / f"agent_{chosen}.txt"
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
    return text, chosen, digest


def new_trace_id() -> str:
    return uuid.uuid4().hex[:12]


def record(entry: dict[str, Any], path: Path | None = None) -> None:
    """Append one JSONL trace record (callers must pass redacted text only)."""
    target = _trace_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), **entry}
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, default=str) + "\n")


def read(path: Path | None = None) -> list[dict[str, Any]]:
    target = _trace_path(path)
    if not target.exists():
        return []
    return [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines() if line.strip()]
