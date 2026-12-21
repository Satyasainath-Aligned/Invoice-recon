"""Tests for the production-hardened Modules 18-20 integrations."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.ml_bridge import ensure_ml_on_path

ensure_ml_on_path()
from recon_ml.evaluate import check_data_readiness, passes_promotion_gate
from recon_ml.features import add_features_row
from recon_ml.llm.chunking import chunk_markdown
from recon_ml.llm.client import OfflineLLM, Reply
from recon_ml.llm.evals import faithfulness, hit_rate
from recon_ml.llm.rag import FALLBACK, ask, parse_answer
from recon_ml.llm.search import Retriever, hybrid


def test_add_features_row_guards_zero_lines_and_preserves_input():
    original = {"vendor": "Acme", "amount": 500.0, "lines": 0, "days_to_due": 5}
    derived = add_features_row(original)
    assert "amount_per_line" not in original
    assert derived["amount_per_line"] is None
    assert derived["due_soon"] == 1
    assert derived["origin"] == "unknown"
    assert derived["vendor_recent_exception_rate"] is None


def test_data_readiness_and_promotion_gates():
    tiny = [{"became_exception": 0} for _ in range(30)]
    readiness = check_data_readiness(tiny)
    assert readiness["ready"] is False
    assert len(readiness["reasons"]) == 2

    weak_report = {
        "holdout": {
            "rows": 50,
            "positives": 12,
            "model": {"recall": 0.4, "precision": 0.1},
            "rule": {"recall": 0.5, "precision": 0.25},
        }
    }
    passed, reasons = passes_promotion_gate(weak_report)
    assert passed is False
    assert any("recall" in r for r in reasons)
    assert any("precision" in r for r in reasons)


def test_scoring_endpoints_auth_and_503_when_no_model(
    client: TestClient,
    seeded_tokens: dict[str, dict[str, str]],
    monkeypatch,
    tmp_path: Path,
):
    missing_model = tmp_path / "models" / "final.joblib"
    monkeypatch.setenv("MODEL_PATH", str(missing_model))

    payload = {"vendor": "Acme Supplies", "amount": 250.0, "vendor_past_exceptions": 1}
    assert client.get("/api/v1/invoices/score/status").status_code == 401
    assert client.post("/api/v1/invoices/score", json=payload).status_code == 401

    status_res = client.get("/api/v1/invoices/score/status", headers=seeded_tokens["viewer"])
    assert status_res.status_code == 200
    assert status_res.json()["deployed"] is False

    score_res = client.post(
        "/api/v1/invoices/score", json=payload, headers=seeded_tokens["viewer"]
    )
    assert score_res.status_code == 503
    assert "No model deployed" in score_res.json()["error"]["message"]


def test_llm_chunking_hybrid_and_auto_reindex(tmp_path: Path):
    long_doc = "# Policy\n\n## Rules\n" + " ".join(f"w{i}" for i in range(100))
    parts = chunk_markdown("pol", long_doc, max_words=40, overlap=10)
    assert [p.id for p in parts] == ["pol#1", "pol#2", "pol#3"]
    assert parts[1].text.startswith("Policy - Rules: w30 ")

    assert hybrid([("a", 9), ("b", 5), ("c", 1)], [("c", 0.9), ("a", 0.8), ("d", 0.1)], k=3) == [
        ("a", 0.0325),
        ("c", 0.0323),
        ("b", 0.0161),
    ]

    (tmp_path / "guide.md").write_text(
        "# Guide\n\n## Runs\nPayment runs happen every Tuesday and Friday.\n",
        encoding="utf-8",
    )
    retriever = Retriever(docs_dir=tmp_path)
    assert retriever.search("Tuesday payment runs", k=1)[0].doc == "guide"

    # Simulate new documentation added while the server is already running.
    (tmp_path / "escalation.md").write_text(
        "# Escalation\n\n## SLA\nHigh severity exceptions escalate after 4 hours.\n",
        encoding="utf-8",
    )
    hits = retriever.search("high severity exceptions escalate hours", k=1)
    assert hits[0].doc == "escalation"

    table_doc = "# Card\n\n| Line | Answer |\n| --- | --- |\n| Leaks | Exclude status column |\n"
    table_chunks = chunk_markdown("card", table_doc)
    assert len(table_chunks) == 1
    assert "Leaks: Exclude status column." in table_chunks[0].text
    assert "---" not in table_chunks[0].text

    golden = [{"question": "When do payment runs happen?", "doc": "guide"}]
    assert hit_rate(retriever, golden, k=2) == 1.0
    assert faithfulness("Payment runs happen Tuesday.", retriever.search("payment runs", k=1)) == 1.0


def test_llm_citation_filtering_retry_and_fallback():
    class Flaky:
        name = "flaky"

        def __init__(self, replies: list[str]):
            self.replies = list(replies)
            self.calls = 0

        def complete(self, system: str, user: str, temperature: float = 0.0, max_tokens: int = 600):
            self.calls += 1
            return Reply(self.replies.pop(0), self.name)

    parsed = parse_answer(
        "```json\n" + json.dumps({"answer": "ok", "sources": ["doc#1", "fake#9"], "confident": True}) + "\n```",
        allowed={"doc#1"},
    )
    assert parsed.sources == ["doc#1"]

    chunks = chunk_markdown("doc", "# Title\n\n## Sec\nInvoices require purchase orders.", max_words=80)
    retriever = Retriever(chunks=chunks)

    flaky = Flaky(["not json", json.dumps({"answer": "ok", "sources": ["doc#1", "bad#2"], "confident": True})])
    ans, _reply, _ctx = ask("purchase orders", retriever, flaky)
    assert flaky.calls == 2
    assert ans.sources == ["doc#1"]

    broken = Flaky(["still broken", "nope"])
    ans2, _reply2, _ctx2 = ask("purchase orders", retriever, broken)
    assert broken.calls == 2
    assert ans2 == FALLBACK


def test_assistant_endpoint_auth_and_offline_answer(
    client: TestClient,
    seeded_tokens: dict[str, dict[str, str]],
    monkeypatch,
):
    monkeypatch.setenv("LLM_PROVIDER", "offline")

    assert client.post("/api/v1/assistant/ask", json={"question": "What is the label?"}).status_code == 401

    res = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What are the leak columns we must exclude in problem card?", "k": 3},
        headers=seeded_tokens["viewer"],
    )
    assert res.status_code == 200
    body = res.json()
    assert body["provider"] == OfflineLLM.name
    assert body["sources"]
    assert any(s.startswith("problem-card#") for s in body["sources"])
    assert "invoices.status" in body["answer"]
