# RAG Evaluation Report — Hybrid Retrieval & Vector Store

## Overview & Setup
- **Benchmark:** 25 golden AP questions defined in `ml/src/recon_ml/llm/evals.py`:
  - **22 documentation questions** (`GOLDEN_AP_QUESTIONS`) spanning top-level docs (`architecture`, `api-spec-v1`, `data-contracts`, `problem-card`, `feature-analysis`, `ml-evaluation-report`) and nested docs (`docs/cloud/environments.md` → `cloud-environments`, `docs/observability/runbook.md` → `observability-runbook`).
  - **3 resolved-exception questions** (`GOLDEN_EXCEPTION_QUESTIONS`) over PII-redacted `exc#<exception_id>` chunks built by `build_exception_chunks()`.
- **Generator:** `OfflineLLM` (deterministic extractive stand-in; no external API keys).
- **Commands run:**
  - Fallback mode (`backend/.venv` without `chromadb` / `sentence-transformers`):
    ```powershell
    $env:PYTHONPATH = "ml/src"
    .\backend\.venv\Scripts\python.exe -m recon_ml.llm.evals
    ```
  - Vector DB mode (`chromadb==1.5.9`, `sentence-transformers==6.3.0`, `all-MiniLM-L6-v2` persisted in `database/chroma/`):
    ```powershell
    $env:PYTHONPATH = "ml/src"
    python -m recon_ml.llm.evals
    ```

## Measured Comparison (`BM25 + TF-IDF` vs `BM25 + ChromaDB`)

| Pipeline | Scope | Questions | `Recall@3` | `MRR@3` | Citation Rate | Keyword Match | Citation Faithfulness |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `BM25 + TF-IDF` (fallback) | Docs only (`docs/**/*.md`) | 22 | 1.000 | 1.000 | 0.864 | 0.591 | 0.909 |
| `BM25 + TF-IDF` (fallback) | Docs + resolved exceptions | 25 | 1.000 | 1.000 | 0.840 | 0.600 | 0.920 |
| `BM25 + ChromaDB` (`all-MiniLM-L6-v2`) | Docs only (`docs/**/*.md`) | 22 | 1.000 | 0.947 | 0.909 | 0.591 | 0.909 |
| `BM25 + ChromaDB` (`all-MiniLM-L6-v2`) | Docs + resolved exceptions | 25 | 1.000 | 1.000 | 0.840 | 0.600 | 0.920 |

## Key Findings
1. **Recursive indexing coverage:** Updating `load_docs()` and `docs_fingerprint()` in `ml/src/recon_ml/llm/chunking.py` to scan `docs/**/*.md` indexed `cloud/environments.md` and `observability/runbook.md` (alongside `mcp-guide.md`) while keeping `<doc>#<n>` chunk IDs backward compatible.
2. **PII-safe resolved-exception memory:** `build_exception_chunks()` filters to `resolved` / `dismissed` exceptions and passes text through `guardrails.redact_pii()` before indexing `exc#<exception_id>` chunks, preventing raw emails, phones, cards, or PANs from entering the vector store.
3. **Citation & fallback comparison:** On `docs_only`, `BM25 + ChromaDB` improved `OfflineLLM` citation rate from `0.864` to `0.909` while matching `1.000` `Recall@3` and `0.909` citation faithfulness (`MRR@3 = 0.947` vs `1.000`). On `docs_plus_exceptions`, both pipelines tied at `1.000` `Recall@3`, `1.000` `MRR@3`, `0.840` citation rate, and `0.920` citation faithfulness.
4. **Zero-install resilience:** When `chromadb` or `sentence-transformers` is absent (or cannot load offline weights), `create_vector_store()` / `Retriever` automatically falls back to stdlib `BM25 + TF-IDF cosine` so the API and test suite pass without extra packages.
