# `ml/` — Data Reasoning, Risk Modeling & RAG Assistant

Kept separate from `backend/`, `frontend/`, and `database/` so model training, evaluation, artifacts, and LLM/RAG code can evolve and scale independently of the core FastAPI service.

## Layout
- `scripts/reasoning_report.py` — Read-only SQLite data-reasoning report (stdlib only).
- `src/recon_ml/features.py` — Shared pre-match feature logic (`add_features`, `add_features_row`) and leak-free point-in-time DB extraction.
- `src/recon_ml/pipeline.py` — Dynamic chronological 3-way split, `ColumnTransformer` + model pipeline, leaderboard, and deterministic fallback rule.
- `src/recon_ml/evaluate.py` — Data-readiness gate, time-based CV, holdout evaluation, calibration table, fairness slices, and promotion gate.
- `src/recon_ml/train.py` — Scheduled champion/challenger training script (optional MLflow logging via `MLFLOW_ENABLED=true`).
- `src/recon_ml/serve.py` — Thread-safe, `mtime_ns`-aware hot-reloading model loader and scoring helpers.
- `src/recon_ml/llm/` — Zero-dependency BM25 + TF-IDF cosine hybrid RAG assistant over `../docs/` (auto-reindexes when docs change; offline default, optional Anthropic/OpenAI/Ollama).
- `models/` — Versioned runtime artifacts (`final.joblib`, `champion.json`, `evaluation.json`); excluded from Git when real models are trained.

## Commands (PowerShell, from `invoice-reconciliation-app/ml`)
```powershell
# 1. Read-only data-reasoning report (no extra packages needed)
python scripts/reasoning_report.py

# 2. Train, evaluate, gate & promote (requires optional risk extras)
$env:PYTHONPATH = "src"
python -m recon_ml.train
```

Note: On Windows, keep your ML venv at a short path (e.g. `$env:UV_PROJECT_ENVIRONMENT = "C:\venvs\recon-ml"`) if installing `mlflow` to avoid the 260-character `MAX_PATH` limit.
