"""SHA-256 model registry and champion/challenger promotion gate for ReconFlow ML (Module 29)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class Registry:
    """File-backed model version index with tamper detection and single-champion promotion."""

    def __init__(self, folder: str | Path = "models"):
        self.folder = Path(folder)
        self.index = self.folder / "registry.json"

    def _load(self) -> dict[str, Any]:
        return json.loads(self.index.read_text(encoding="utf-8")) if self.index.exists() else {"models": {}}

    def _save(self, data: dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self.index.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def versions(self, name: str) -> list[dict[str, Any]]:
        return self._load()["models"].get(name, [])

    def register(
        self,
        name: str,
        model: dict[str, Any],
        metrics: dict[str, Any],
        data: str,
        stage: str = "staging",
    ) -> int:
        index = self._load()
        entries = index["models"].setdefault(name, [])
        version = len(entries) + 1
        text = json.dumps(model, indent=2, sort_keys=True)
        filename = f"{name}-v{version}.json"
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / filename).write_text(text + "\n", encoding="utf-8")
        entries.append(
            {
                "version": version,
                "stage": stage,
                "file": filename,
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "metrics": metrics,
                "data": data,
                "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
        )
        self._save(index)
        return version

    def get(self, name: str, stage: str = "production") -> tuple[dict[str, Any], dict[str, Any]]:
        entry = next((e for e in self.versions(name) if e["stage"] == stage), None)
        if entry is None:
            raise LookupError(f"no {stage} version of {name}")
        text = (self.folder / entry["file"]).read_text(encoding="utf-8").rstrip("\n")
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != entry["sha256"]:
            raise ValueError(f"{entry['file']} was modified after registration")
        return entry, json.loads(text)

    def promote(self, name: str, version: int) -> None:
        index = self._load()
        entries = index["models"].get(name, [])
        target = next((e for e in entries if e["version"] == version), None)
        if target is None:
            raise LookupError(f"no version {version} of {name}")
        for entry in entries:
            if entry["version"] != version and entry["stage"] == "production":
                entry["stage"] = "archived"
        target["stage"] = "production"
        target["promoted"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._save(index)


def decide_challenger(
    champion_acc: float,
    challenger_acc: float,
    agreement: float,
    margin: float = 0.02,
    min_agreement: float = 0.80,
) -> str:
    """Return 'promote', 'review', or 'keep' comparing a challenger against the champion."""
    if challenger_acc - champion_acc < margin:
        return "keep"
    if agreement < min_agreement:
        return "review"
    return "promote"
