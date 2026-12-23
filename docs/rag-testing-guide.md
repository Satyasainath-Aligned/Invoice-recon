# Testing RAG end to end

ReconFlow has two retrieval paths that Ask AI can use:

| Path | What it answers | Tool | Code |
| --- | --- | --- | --- |
| Docs RAG | Policy, architecture, how-to, past resolved exceptions | `search_docs` | `ml/src/recon_ml/llm/search.py`, `vector_store.py` |
| Data RAG | Synced vendors, invoices, payments, exceptions, sources, syncs | `search_data`, `rank_vendors`, `source_summary` | `ml/src/recon_ml/llm/data_search.py`, `backend/src/app/services/rag_index_service.py` |

Exact numbers (counts, totals, rankings, per-source comparisons) never come from retrieval text. They come from SQL tools.

## 1. Automated tests (no API key, no network)

```powershell
cd backend
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m pytest -q
```

Expect `162 passed, 3 skipped` (the skips need `pandas`). Useful subsets:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\test_rag_index.py      # data RAG: index, retrieval, tools, scale, providers
.\.venv\Scripts\python.exe -m pytest -q tests\test_vector_rag.py     # docs RAG: chunking, vector store, fallback
.\.venv\Scripts\python.exe -m pytest -q tests\test_assistant_m21.py  # agent loop, guardrails, budget, provider outage
```

## 2. Retrieval quality numbers

Data RAG (generates questions from your database, reports recall@k and MRR):

```powershell
cd backend
$env:PYTHONPATH = "src;."
.\.venv\Scripts\python.exe tests\rag_eval.py
```

Healthy: recall@5 at or near 1.00 on every family (invoice_id, payment_id, vendor_name, exception_category, source). The cases are generated from the same data the retriever was tuned on, so also try your own paraphrases (section 4).

Docs RAG (25 golden questions):

```powershell
$env:PYTHONPATH = "ml/src"
.\backend\.venv\Scripts\python.exe -m recon_ml.llm.evals
```

See `docs/rag-evaluation-report.md` for the expected numbers. Without `chromadb` it uses the TF-IDF fallback; with it, install the `ml` extras to compare.

## 3. API checks

Start the backend, log in, then call the endpoints with a bearer token (any role can read; `reindex` needs clerk or admin).

| Call | What to look for |
| --- | --- |
| `GET /api/v1/rag/status` | `documents` is about invoices + payments + vendors + exceptions + sources + syncs; `stale` is `false` after a sync; `embedder` is `hashing-v2-384` unless you configured a provider; `embedder_warning` is empty |
| `GET /api/v1/rag/search?q=status of INV-001&k=3` | `invoice:INV-001` first |
| `GET /api/v1/rag/search?q=most recent sync&k=3` | newest `sync:` id first |
| `POST /api/v1/rag/reindex` (clerk/admin) | returns counts; a second call embeds 0 documents |
| Same calls as a viewer to `reindex` | `403` with the standard error envelope |

## 4. Ask AI questions (UI: top bar, Ask AI)

Run each and check the "tool:" chip under the answer.

| Question | Expected tool | Check |
| --- | --- | --- |
| Which vendor has the most open exceptions? | `rank_vendors` | top vendor and count match Vendors page and the SQL below |
| What did each data source bring in and how do they compare? | `source_summary` | per-source invoice counts add up to the dashboard total |
| What happened in the most recent sync? | `search_data` | cites a `sync:` id with the newest timestamp |
| Status of INV-001 | `get_invoice` | matches the Invoices page |
| How was a duplicate payment resolved before? | `search_data` | cites `exception:` ids |
| What does the architecture doc say about matching rules? | `search_docs` | cites a `doc#n` id |
| Ask something it cannot know (for example, "Who is the CEO?") | none | says it cannot answer; never invents a vendor or number |

Cross-check one ranking against the database:

```sql
SELECT v.name, COUNT(*) AS open_exceptions
FROM exceptions e
JOIN invoices i ON i.invoice_id = e.invoice_id
JOIN vendors v ON v.id = i.vendor_id
WHERE e.status = 'open'
GROUP BY v.name ORDER BY open_exceptions DESC LIMIT 5;
```

(Table and column names follow `backend/src/app/db/schema.py`; adjust if they differ.)

## 5. Freshness: new data becomes answerable

1. Note the document count from `/rag/status`.
2. Upload a CSV or run a sync (top bar, Upload CSV, or wait for the 3-hour sync).
3. Within about a minute (`RAG_MIN_REFRESH_SECONDS`), `/rag/status` shows the new count and `stale: false`.
4. Ask about a record from the new data; it should be found by ID and by vendor name.
5. The drawer strip ("Knows N records") updates after Refresh.

## 6. Failure modes to try on purpose

| Do this | Expected |
| --- | --- |
| Set `LLM_PROVIDER=offline` in `.env`, restart | Ask AI still answers from live tools |
| Exhaust the provider's rate limit (Groq free tier is 100 requests per day on `gpt-oss-120b`) | Answers still arrive, with a note that the AI model was unavailable. No 500. |
| Set `EMBEDDING_PROVIDER=openai` with a wrong `EMBEDDING_BASE_URL` | Search still works on hashing; `/rag/status` shows `embedder_warning` |
| Ask with an email or card number in the question | Logged and traced text is redacted (check the trace in the assistant history) |
| Daily LLM budget spent | `429` (deliberate stop, not degraded) |

## 7. Postgres and scale (optional)

Run the migrations and the RAG service against a throwaway `postgres:16` container:

```powershell
docker run -d --name reconflow-pg-test -e POSTGRES_PASSWORD=testpw -e POSTGRES_DB=recon -p 55432:5432 postgres:16-alpine
$env:DATABASE_URL = "postgresql+psycopg://postgres:testpw@127.0.0.1:55432/recon"
cd backend; alembic upgrade head
docker rm -f reconflow-pg-test
```

Scale: the in-memory index is about 460 MB per 300k documents and searches in 20 to 224 ms with numpy. Beyond that, move vectors to pgvector.

## What this does not prove

- The default embedder is a hashing embedder, not a trained semantic model. It handles IDs, names, and the synonym list well; unusual paraphrases can miss. Set `EMBEDDING_*` to a real provider and rerun `tests\rag_eval.py` to compare.
- The language model can still misread prose. Numbers are checked against tool output; wording is not.
- A real embeddings provider has only been tested against a local fake endpoint.
