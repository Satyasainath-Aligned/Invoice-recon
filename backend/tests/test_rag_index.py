"""RAG over synced data: embeddings, hybrid retrieval, incremental indexing, post-sync refresh, API."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from app.core.ml_bridge import ensure_ml_on_path
from app.db.schema import invoices, payments, rag_documents, vendors
from app.db.seed import seed_sample_data
from app.repositories.rag_repo import RagRepository
from app.services.rag_index_service import KINDS, RagIndexService
from app.services.sync_scheduler import RealDataSyncService

ensure_ml_on_path()
from recon_ml.llm.data_search import DataDoc, DataRetriever  # noqa: E402
from recon_ml.llm.embeddings import HashingEmbedder, cosine  # noqa: E402

from tests.test_sync_scheduler import _fake_nyc_fetcher  # noqa: E402


def _later() -> datetime:
    """A change a few minutes after the seed, like a real later sync (SQLite timestamps are per-second)."""
    return datetime.now(timezone.utc) + timedelta(minutes=5)


@pytest.fixture()
def index(client, db_engine, seeded_tokens):
    """A service over the seeded sample ledger (after a reconciliation run, so exceptions exist)."""
    seed_sample_data(db_engine)
    assert client.post("/api/v1/reconcile/run", headers=seeded_tokens["clerk"]).status_code == 200
    return RagIndexService(RagRepository(db_engine), HashingEmbedder(), min_refresh_seconds=0)


# ---------------------------------------------------------------- embeddings


def test_hashing_embedder_is_deterministic_normalised_and_meaningfully_close():
    emb = HashingEmbedder()
    a, a2 = emb.embed(["invoice overdue from vendor"])[0], emb.embed(["invoice overdue from vendor"])[0]
    assert a == a2 and len(a) == emb.dim
    assert math.isclose(math.sqrt(sum(x * x for x in a)), 1.0, rel_tol=1e-6)

    late = emb.embed(["payment is late and past due"])[0]
    overdue = emb.embed(["overdue payment"])[0]
    unrelated = emb.embed(["quarterly tax filing calendar"])[0]
    assert cosine(late, overdue) > cosine(late, unrelated)
    # typo robustness through character n-grams
    typo = cosine(emb.embed(["reconciliation"])[0], emb.embed(["reconcilation"])[0])
    other = cosine(emb.embed(["reconciliation"])[0], emb.embed(["calendar"])[0])
    assert typo > 0.3 and typo > 5 * abs(other)


def test_retriever_exact_id_intent_kind_filter_and_embedder_failure():
    emb = HashingEmbedder()
    docs = [
        DataDoc("invoice:INV-100", "invoice", "Invoice INV-100 from vendor Acme amount 10.00"),
        DataDoc("invoice:INV-200", "invoice", "Invoice INV-200 from vendor Beta amount 20.00"),
        DataDoc("source:nyc", "source", "Data source nyc: municipal feed with 2 invoices"),
        DataDoc("vendor:1", "vendor", "Vendor Acme: 1 invoice, one open exception"),
    ]
    retriever = DataRetriever(docs, emb.embed([d.text for d in docs]), emb)

    assert retriever.search("tell me about inv-200", k=1)[0].key == "invoice:INV-200"
    assert retriever.search("which data source feeds us", k=1)[0].key == "source:nyc"
    assert {h.kind for h in retriever.search("acme", k=4, kinds={"vendor"})} == {"vendor"}
    assert retriever.search("   ") == []

    class Broken:
        name, dim = "broken", 4

        def embed(self, _texts):
            raise RuntimeError("embedding API down")

    retriever.embedder = Broken()  # dense side fails, keyword + exact-ID still answer
    assert retriever.search("INV-100", k=1)[0].key == "invoice:INV-100"


# ---------------------------------------------------------------- chroma vector store


def test_vectors_live_in_chroma_and_follow_adds_updates_and_deletes(index, db_engine):
    first = index.sync()
    status = index.status()
    assert status["vector_store"] == "chroma" and status["vector_store_warning"] is None
    assert status["chroma_documents"] == first["documents"]
    assert index.search("which invoices are overdue", k=3)  # dense side answers through Chroma

    assert index.sync()["embedded"] == 0  # unchanged data: nothing is written again

    with db_engine.begin() as conn:
        conn.execute(invoices.update().where(invoices.c.invoice_id == "INV-002").values(notes="Vendor called about a late fee", updated_at=_later()))
        conn.execute(text("DELETE FROM exceptions"))
    second = index.sync()
    assert second["removed"] > 0
    assert index.status()["chroma_documents"] == second["documents"]  # deletes propagated, no duplicates


def test_chroma_is_rebuilt_from_the_table_when_its_folder_is_lost(index, tmp_path, monkeypatch):
    first = index.sync()
    monkeypatch.setenv("RAG_CHROMA_DIR", str(tmp_path / "fresh-chroma"))  # as if database/chroma was wiped
    restarted = RagIndexService(index.repo, HashingEmbedder(), min_refresh_seconds=0)
    restarted.ensure_fresh(force=True)
    assert restarted.status()["chroma_documents"] == first["documents"]
    assert restarted.search("INV-002", k=1)[0].key == "invoice:INV-002"


def test_database_mode_keeps_vectors_in_memory_only(index, monkeypatch):
    monkeypatch.setenv("RAG_VECTOR_STORE", "database")
    svc = RagIndexService(index.repo, HashingEmbedder(), min_refresh_seconds=0)
    svc.sync()
    assert svc.status()["vector_store"] == "database" and svc.search("INV-002", k=1)


def test_embedder_switch_uses_a_separate_chroma_collection(index):
    index.sync()
    other = RagIndexService(index.repo, HashingEmbedder(128), min_refresh_seconds=0)
    other.sync()
    assert index._chroma.collection_name != other._chroma.collection_name
    assert index._chroma.count() > 0 and other._chroma.count() > 0


# ---------------------------------------------------------------- indexing


def test_sync_indexes_every_kind_and_is_incremental(index, db_engine):
    first = index.sync()
    assert first["documents"] == first["embedded"] > 0 and first["removed"] == 0
    kinds = set(index.repo.stats()["by_kind"])
    assert {"vendor", "invoice", "payment", "exception", "source", "overview", "run"} <= kinds <= set(KINDS)

    again = index.sync()
    assert again["embedded"] == 0 and again["documents"] == first["documents"]

    # one invoice changes -> only that invoice (and aggregates that mention it) are re-embedded
    with db_engine.begin() as conn:
        conn.execute(invoices.update().where(invoices.c.invoice_id == "INV-002").values(notes="Vendor called about a late fee", updated_at=_later()))
    changed = index.sync()
    assert 1 <= changed["embedded"] < first["documents"] // 4
    assert "late fee" in {r["doc_key"]: r["text"] for r in index.repo.load_documents(index.embedder.name)}["invoice:INV-002"]


def test_removed_records_are_deleted_and_embedder_switch_reembeds(index, db_engine):
    index.sync()
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM exceptions"))
    removed = index.sync()
    assert removed["removed"] > 0
    assert not [k for k in index.repo.stored_hashes() if k.startswith("exception:")]

    switched = RagIndexService(index.repo, HashingEmbedder(128), min_refresh_seconds=0).sync()
    assert switched["embedded"] == switched["documents"]  # different vector space -> nothing is reused
    assert index.repo.stats()["by_embedder"] == {"hashing-v2-128": switched["documents"]}


def test_pii_is_redacted_before_it_is_stored(index, db_engine):
    with db_engine.begin() as conn:
        conn.execute(invoices.update().where(invoices.c.invoice_id == "INV-003").values(notes="Contact jane.doe@vendor.example"))
    index.sync()
    with db_engine.connect() as conn:
        stored = conn.execute(select(rag_documents.c.text).where(rag_documents.c.doc_key == "invoice:INV-003")).scalar_one()
    assert "@vendor.example" not in stored and "jane.doe" not in stored


def test_search_finds_records_by_meaning_and_new_data_appears_without_manual_reindex(index, db_engine, client, seeded_tokens):
    hits = index.search("late fee")  # nothing mentions it yet
    assert hits == [] or all("late fee" not in h.text for h in hits)

    with db_engine.begin() as conn:
        conn.execute(invoices.update().where(invoices.c.invoice_id == "INV-004").values(notes="Vendor disputes a late fee", updated_at=_later()))
    # ensure_fresh notices the ledger fingerprint moved and re-indexes before answering
    assert "invoice:INV-004" in {h.key for h in index.search("disputed late fee", k=3)}

    vendor = index.search("Zen Office", k=1, kinds=["vendor"])
    assert vendor and vendor[0].kind == "vendor"


def test_every_sync_refreshes_the_index_and_hook_failures_do_not_fail_the_sync(client, seeded_tokens):
    app = client.app
    calls: list[int] = []

    def hook():
        calls.append(1)
        return {"documents": 7, "embedded": 3, "removed": 0, "embedder": "x", "seconds": 0.1}

    def build(on_synced):
        return RealDataSyncService(
            ingestion_service=app.state.ingestion_service,
            reconciliation_service=app.state.reconciliation_service,
            audit_repo=app.state.audit_repo,
            fetcher=_fake_nyc_fetcher,
            enabled=False,
            on_synced=on_synced,
        )

    ok = build(hook).run_sync(trigger="manual")
    assert ok["ok"] is True and calls == [1] and ok["summary"]["index"]["embedded"] == 3

    def boom():
        raise RuntimeError("index exploded")

    bad = build(boom).run_sync(trigger="manual")
    assert bad["ok"] is True and "index exploded" in bad["summary"]["index"]["error"]


# ---------------------------------------------------------------- API + assistant


def test_rag_api_rbac_status_search_and_reindex(client, db_engine, seeded_tokens):
    seed_sample_data(db_engine)
    viewer, clerk = seeded_tokens["viewer"], seeded_tokens["clerk"]

    assert client.get("/api/v1/rag/status").status_code == 401
    assert client.post("/api/v1/rag/reindex", headers=viewer).status_code == 403

    reindex = client.post("/api/v1/rag/reindex", json={"full": True}, headers=clerk)
    assert reindex.status_code == 200 and reindex.json()["documents"] > 0

    status = client.get("/api/v1/rag/status", headers=viewer).json()
    assert status["documents"] == reindex.json()["documents"] and status["embedder"].startswith("hashing")
    assert status["stale"] is False and status["by_kind"]["invoice"] > 0

    found = client.get("/api/v1/rag/search?q=INV-001&k=3", headers=viewer).json()
    assert found and any(h["id"] == "invoice:INV-001" for h in found)
    assert client.get("/api/v1/rag/search?q=ab", headers=viewer).status_code == 422
    assert client.get("/api/v1/rag/search?q=vendors&kind=bogus", headers=viewer).status_code == 422


def test_assistant_uses_search_data_and_cites_data_ids(client, db_engine, seeded_tokens):
    seed_sample_data(db_engine)
    client.post("/api/v1/rag/reindex", headers=seeded_tokens["clerk"])
    res = client.post(
        "/api/v1/assistant/ask",
        json={"question": "Tell me about vendor Zen Office"},
        headers=seeded_tokens["viewer"],
    )
    assert res.status_code == 200
    body = res.json()
    assert "search_data" in body["tools"]
    assert any(src.startswith(("vendor:", "invoice:")) for src in body["sources"])
    assert "Zen Office" in body["answer"]


def test_rank_vendors_is_exact_and_matches_sql(index, db_engine):
    from sqlalchemy import func

    ranking = index.rank_vendors("invoice_count", limit=3)
    with db_engine.connect() as conn:
        expect = conn.execute(
            select(vendors.c.vendor_id, func.count(invoices.c.invoice_id).label("n"))
            .join(invoices, invoices.c.vendor_id == vendors.c.vendor_id)
            .group_by(vendors.c.vendor_id)
            .order_by(func.count(invoices.c.invoice_id).desc(), vendors.c.name)
            .limit(3)
        ).all()
    assert [(r["vendor_id"], int(r["value"])) for r in ranking] == [(e.vendor_id, e.n) for e in expect]
    assert all(r["id"] == f"vendor:{r['vendor_id']}" for r in ranking)

    open_exc = index.rank_vendors("open_exceptions", limit=10)
    assert open_exc and open_exc == sorted(open_exc, key=lambda r: -r["value"])
    assert index.rank_vendors("invoice_count", origin="no_such_source") == []
    with pytest.raises(ValueError):
        index.rank_vendors("bogus")


def test_source_summary_is_exact_and_comparison_questions_use_it(client, db_engine, seeded_tokens):
    from recon_ml.llm.agent import is_source_comparison

    assert is_source_comparison("what did each data source bring in and how do they compare?")
    assert is_source_comparison("compare the sources")
    assert not is_source_comparison("how many open invoices are there")

    seed_sample_data(db_engine)
    client.post("/api/v1/reconcile/run", headers=seeded_tokens["clerk"])
    with db_engine.begin() as conn:  # make the ledger multi-source like a real synced one
        conn.execute(invoices.update().where(invoices.c.invoice_id.in_(["INV-001", "INV-002", "INV-003"])).values(origin="nyc_hpd"))
    svc = RagIndexService(RagRepository(db_engine), HashingEmbedder(), min_refresh_seconds=0)
    rows = {r["source"]: r for r in svc.source_summary()}
    with db_engine.connect() as conn:
        expect = conn.execute(text("select count(*), coalesce(sum(amount),0) from invoices where origin='nyc_hpd'")).one()
        statuses = dict(conn.execute(text("select status, count(*) from invoices where origin='nyc_hpd' group by status")).all())
    nyc = rows["nyc_hpd"]
    assert nyc["invoices"] == expect[0] == 3 and nyc["total_amount"] == round(expect[1], 2)
    assert (nyc["matched"], nyc["open"], nyc["in_exception"]) == tuple(statuses.get(s, 0) for s in ("matched", "open", "exception"))
    assert nyc["id"] == "source:nyc_hpd"

    res = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What did each data source bring in and how do they compare?"},
        headers=seeded_tokens["viewer"],
    )
    body = res.json()
    assert "source_summary" in body["tools"] and "source:nyc_hpd" in body["sources"]
    assert "3 invoices" in body["answer"]


def test_ranking_question_routes_to_rank_vendors_and_cites_vendors(client, db_engine, seeded_tokens):
    from recon_ml.llm.agent import ranking_metric

    assert ranking_metric("which vendor has the most open exceptions?") == "open_exceptions"
    assert ranking_metric("top vendors by unpaid amount") == "unpaid_amount"
    assert ranking_metric("which vendor has the highest total invoice amount") == "invoice_amount"
    assert ranking_metric("how many invoices are open") is None

    seed_sample_data(db_engine)
    client.post("/api/v1/reconcile/run", headers=seeded_tokens["clerk"])
    res = client.post(
        "/api/v1/assistant/ask",
        json={"question": "Which vendor has the most exceptions?"},
        headers=seeded_tokens["viewer"],
    )
    body = res.json()
    assert res.status_code == 200 and "rank_vendors" in body["tools"]
    assert body["sources"] and all(s.startswith("vendor:") for s in body["sources"])


def test_numbers_in_answers_must_be_traceable_to_tool_output():
    from recon_ml.llm.agent import ungrounded_numbers

    steps = [{"tool": "search_data", "args": {}, "result": {"extracts": [{"id": "source:x", "text": "164 invoices, total 2,024,180.79 (13.2% rate) INV-211602816"}]}}]
    ok = "**Summary:** 164 invoices totalling $2,024,180.79 at 13.2% for INV-211602816 on 2026-12-22 (run:3)."
    assert ungrounded_numbers(ok, "tell me about x", steps) == []
    assert ungrounded_numbers("There are 189 invoices worth 3,500,000.", "q", steps) == ["189", "3500000"]
    assert ungrounded_numbers("5 vendors listed", "q", steps) == []  # small counts may be derived from a list
    assert ungrounded_numbers("anything 999999", "q", []) == []  # no evidence step, nothing to verify against
    assert ungrounded_numbers("you asked about 4242", "show me 4242", steps) == []


def test_scaled_forms_of_grounded_figures_are_accepted():
    from recon_ml.llm.agent import ungrounded_numbers

    steps = [{"tool": "t", "args": {}, "result": {"text": "total 2,024,180.79 and 856,288.88"}}]
    assert ungrounded_numbers("about $2.02M, or 2,024K", "q", steps) == []
    assert ungrounded_numbers("roughly $856.3k", "q", steps) == []
    assert ungrounded_numbers("about $3.5M", "q", steps) == ["3.5"]


def test_answer_without_any_tool_result_is_dropped_after_one_nudge():
    from recon_ml.llm import agent as A
    from recon_ml.llm.client import Reply

    class Stubborn:
        calls = 0

        def complete(self, system, transcript, **_k):
            Stubborn.calls += 1
            self.last = transcript
            return Reply('{"answer": "Vendor XYZ Corp has the most.", "sources": [], "confident": true}', "x", None, None)

    class Tools:
        specs = {"rank_vendors": ()}

        def describe(self):
            return "- rank_vendors"

        def run(self, *_a):
            raise AssertionError("no tool should run")

    llm = Stubborn()
    result, replies = A.run("Which vendor has the most open exceptions?", Tools(), llm)
    assert result.answer == A.GIVE_UP and result.confident is False and len(replies) == 2
    assert "rank_vendors with metric open_exceptions" in llm.last  # the nudge names the exact tool


def test_recency_applies_to_sync_and_run_kinds_even_when_the_caller_filters_by_kind():
    emb = HashingEmbedder()
    docs = [DataDoc(f"run:{n}", "run", f"Reconciliation run #{n} completed, 755 invoices considered") for n in (1, 3, 11, 16)]
    docs += [DataDoc("invoice:INV-100", "invoice", "Invoice INV-100 from Acme")]
    r = DataRetriever(docs, emb.embed([d.text for d in docs]), emb)
    assert r.search("most recent run", k=1, kinds={"run"})[0].key == "run:16"
    assert [h.key for h in r.search("latest sync results", k=3, kinds={"run"})][:1] == ["run:16"]


def test_unverified_figure_lowers_confidence_and_is_flagged():
    from recon_ml.llm import agent as A

    class Scripted:
        def __init__(self):
            self.replies = iter(
                [
                    '{"tool": "search_docs", "args": {"query": "matching engine"}}',
                    '{"answer": "It matches 87,654 pairs.", "sources": [], "confident": true}',
                ]
            )

        def complete(self, *_a, **_k):
            from recon_ml.llm.client import Reply

            return Reply(next(self.replies), "scripted", None, None)

    class Tools:
        def describe(self):
            return "- search_docs"

        def run(self, name, args):
            return {"extracts": [{"id": "d#1", "text": "six deterministic rules"}]}

    result, _ = A.run("how does matching work", Tools(), Scripted())
    assert result.confident is False and "87654" in result.answer and "could not verify" in result.answer


def test_retrieval_quality_floor_on_generated_and_held_out_cases(index, db_engine):
    """Generated cases come from the ledger; the held-out ones were written after tuning and never used to tune."""
    from tests.rag_eval import Case, build_cases, evaluate, format_report

    index.sync()
    report = evaluate(index, build_cases(db_engine))
    assert report.overall("recall") >= 0.9 and report.overall("mrr") >= 0.75, format_report(report)

    with db_engine.connect() as conn:
        by_cat = lambda cat: {f"exception:{i}" for i in conn.execute(text("select exception_id from exceptions where category=:c"), {"c": cat}).scalars()}  # noqa: E731
        held_out = [
            Case("held_out", "anything about kite logistics", {"vendor:3"}),
            Case("held_out", "find bank payment p-005", {"payment:P-005"}),
            Case("held_out", "which payments were made two times", by_cat("duplicate"), ["exception"]),
            Case("held_out", "which invoices have no bank payment at all", by_cat("missing_payment"), ["exception"]),
            Case("held_out", "paid amount does not equal the invoiced amount", by_cat("value_mismatch"), ["exception"]),
        ]
    held = evaluate(index, [c for c in held_out if c.relevant])
    assert held.overall("recall") >= 0.8, format_report(held)


def test_retriever_stays_correct_with_many_irrelevant_documents():
    """Inverted-index BM25 + ID/name tables: the needle is found among thousands of look-alike invoices."""
    emb = HashingEmbedder()
    docs = [
        DataDoc(f"invoice:INV-{i}", "invoice", f"Invoice INV-{i} from vendor 'Vendor {i % 50}': amount {i}.00, status open.")
        for i in range(3000)
    ]
    docs += [DataDoc(f"vendor:{n}", "vendor", f"Vendor 'Vendor {n}' (vendor id {n}). 60 invoice(s).") for n in range(50)]
    docs += [DataDoc("vendor:900", "vendor", "Vendor 'Quantum Freight Partners' (vendor id 900). 1 invoice(s).")]
    docs += [DataDoc("sync:7", "sync", "Sync event 7: synced 11 invoices"), DataDoc("sync:42", "sync", "Sync event 42: synced 5 invoices")]
    r = DataRetriever(docs, emb.embed([d.text for d in docs]), emb)

    assert r.search("status of inv-2718", k=1)[0].key == "invoice:INV-2718"  # key match outranks mentions
    assert r.search("tell me about quantum freight partners", k=1)[0].key == "vendor:900"
    assert r.search("what did the latest sync do", k=1)[0].key == "sync:42"
    only_vendors = r.search("vendor 7 invoices", k=10, kinds={"vendor"})
    assert only_vendors and {h.kind for h in only_vendors} == {"vendor"}
    assert r.search("zzzz qqqq", k=3) == [] or all(h.score > 0 for h in r.search("zzzz qqqq", k=3))


@pytest.fixture()
def fake_embeddings_server():
    """A local OpenAI-compatible /v1/embeddings endpoint (no network, no key): out-of-order items, one 500, un-normalised."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    state = {"requests": 0, "inputs": 0, "fail_first": True}
    inner = HashingEmbedder(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a):  # keep test output quiet
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["requests"] += 1
            if state["fail_first"]:
                state["fail_first"] = False
                self.send_response(500)
                self.end_headers()
                return
            vectors = [[3.0 * x for x in v] for v in inner.embed(body["input"])]  # deliberately not unit length
            state["inputs"] += len(vectors)
            data = [{"object": "embedding", "index": i, "embedding": v} for i, v in enumerate(vectors)][::-1]
            payload = json.dumps({"object": "list", "data": data, "model": body["model"], "usage": {"prompt_tokens": 1, "total_tokens": 1}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", state
    server.shutdown()


def test_openai_compatible_embedder_end_to_end_against_a_local_endpoint(fake_embeddings_server, index, monkeypatch):
    from recon_ml.llm.embeddings import OpenAICompatibleEmbedder

    url, state = fake_embeddings_server
    monkeypatch.setenv("EMBEDDING_API_KEY", "test-key")
    emb = OpenAICompatibleEmbedder("fake-embed-1", url, batch_size=16, max_retries=3)

    vecs = emb.embed(["alpha", "beta", "gamma"])
    assert state["requests"] == 2  # first request got a 500 and was retried by the client
    assert len(vecs) == 3 and emb.dim == 32 and emb.name == "openai:fake-embed-1"
    assert all(math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-6) for v in vecs)  # normalised
    expected = HashingEmbedder(32).embed(["alpha"])[0]  # response order restored from `index`
    assert all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(vecs[0], expected))

    service = RagIndexService(index.repo, emb, min_refresh_seconds=0)
    result = service.sync()
    assert result["embedder"] == "openai:fake-embed-1" and result["embedded"] == result["documents"]
    assert state["inputs"] >= result["documents"]  # batched, every document sent exactly once
    assert service.status()["semantic"] is True
    assert {h.kind for h in service.search("Zen Office", k=3)} & {"vendor", "invoice"}
    assert service.sync()["embedded"] == 0  # incremental with a remote embedder too: no API calls when nothing changed


def test_unreachable_embedding_api_degrades_to_keyword_search_instead_of_failing(index):
    from recon_ml.llm.embeddings import OpenAICompatibleEmbedder

    index.sync()  # index built earlier with the offline embedder
    dead = OpenAICompatibleEmbedder("m", "http://127.0.0.1:9/v1", timeout=1.0, max_retries=0)
    service = RagIndexService(index.repo, dead, min_refresh_seconds=0)
    service.ensure_fresh(force=True)  # must not raise even though every embedding call fails
    assert service.status()["last_error"]
    assert service.search("INV-001", k=3) == []  # nothing indexed under the new embedder yet, and no crash


def test_misconfigured_embedding_provider_falls_back_to_offline_and_reports_it(index, monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "openai")
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    service = RagIndexService(index.repo, None, min_refresh_seconds=0)
    status = service.status()
    assert status["embedder"].startswith("hashing") and "EMBEDDING_MODEL" in status["embedder_warning"]
    assert service.sync()["embedded"] > 0


def test_rag_documents_table_in_runtime_grants():
    from app.db.roles import GRANTS

    stmt = next(s for s in GRANTS if "rag_documents" in s)
    assert "SELECT" in stmt and "DELETE" in stmt
