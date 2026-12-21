# Problem card: Invoice & Payment Reconciliation

Complete and review before training any predictive model on this application's database.
To re-check the live numbers read-only, run from `invoice-reconciliation-app/ml`:

```powershell
python scripts/reasoning_report.py
```

| Line | Answer |
| --- | --- |
| Question (yes or no, about the future) | Will this newly received invoice end up in the exception queue? (Deterministic matching itself stays rule-based.) |
| Label (column, and what 1 means) | Derived `became_exception`: `1` when at least one row in `exceptions` references `invoices.invoice_id`, `0` otherwise. Current `dev.db` snapshot has 30 seeded invoices (`15 open`, `11 matched`, `4 exception`) and 0 rows in `exceptions` / `reconciliation_runs`, so 4 rows currently disagree with the `exceptions` table until reconciliation runs are executed. |
| Moment of prediction (when we must answer) | At invoice receipt / ingestion, strictly before matching and exception triage run. |
| Features (only what we know at that moment) | Available today: `vendor` (`vendors.name`), `amount`, `due_date`, and point-in-time `vendor_past_exceptions` (count of strictly earlier exceptions for that vendor). Missing schema fields to add later: `received_on` (business receipt date separate from DB `created_at`), `has_po` / `po_number`, `line_count`, and vendor `origin` (`domestic` / `import`). |
| Leaks we found (and when they are recorded) | Exclude `invoices.status` and `invoices.updated_at` (mutated by reconciliation), `invoices.notes` (if edited during triage), and anything from `exceptions` (`category`, `severity`, `resolution_note`, `resolved_at`), `reconciliation_matches` (`match_type`, `confidence`), or `payments` (arrives after invoice receipt). |
| Action (what a person does with a 1) | An AP clerk reviews flagged invoices early to verify vendor details, amounts, and PO backing before they stall in the exception queue. |
| Cost of a miss (fn) vs a false alarm (fp) | A miss (fn) delays payment, risks late fees, and causes urgent exception rework; a false alarm (fp) costs a few minutes of upfront clerk review. Missing exceptions is more costly than checking a few extra clean invoices. |
| Metric we will report, and why | Recall and precision on `became_exception = 1`, with recall as the primary metric because exceptions are typically a minority class. Accuracy alone is misleading — on `dev.db` right now, predicting `0` for every row scores `1.0` accuracy with `0.0` recall. |
| Baseline to beat (numbers from the report) | Current `dev.db` (`30` invoices, `0` recorded `exceptions`, split at `due_date = 2027-01-11` -> `22` train / `8` test): majority `accuracy 1.0`, `precision 0.0`, `recall 0.0`; `amount >= 2087.61` rule `accuracy 0.625`, `precision 0.0`, `recall 0.0`; `vendor_past_exceptions >= 1` rule `accuracy 1.0`, `precision 0.0`, `recall 0.0`. Re-run after reconciliation runs populate `exceptions` and enough labeled history accumulates. |
| Who might be served worse (groups) | Currently sliced by `vendor` (`Acme Supplies`, `Blue River Ltd`, `Nova Traders`, `Orbit Foods`, `Zen Office` — all `n/a (0 positives)` in `dev.db`). Once a vendor `origin` / region column is added, track recall per `origin` as well so smaller or import vendors are not systematically missed. |
| Decision: ML now, a rule now, or not ML | **Not ML yet — keep rule-based reconciliation and log clean labeled runs first.** With only 30 invoices and 0 rows in `exceptions`, there is no valid training set yet. Run reconciliation workflows, capture missing pre-match fields (`received_on`, `has_po`, `line_count`, `origin`), and revisit ML only once at least a few hundred labeled invoices and sufficient test positives exist. |

## Schema & Data Readiness Checklist
- [ ] Run reconciliation jobs so `reconciliation_runs`, `reconciliation_matches`, and `exceptions` reflect real outcomes (resolving the current 4-row `status` vs `exceptions` mismatch in `dev.db`).
- [ ] Add `received_on` (business date) to `invoices` so batch imports do not distort chronological time splits based on `created_at`.
- [ ] Prioritize adding **`has_po` / `po_number`** and vendor **`origin`** (`domestic` / `import`) — Module 19 permutation importance showed these two carry nearly all predictive signal (`0.066` and `0.030` AP drop; the other 6 features were near zero or negative).
- [ ] Add `line_count` (`lines`) to `invoices` so `amount_per_line` is populated without relying on imputation.
- [ ] Never display uncalibrated `class_weight="balanced"` scores as "% probability" — Module 19 showed `0.884` predicted vs `0.312` actual in the top band. Keep `score_warning` surfaced until calibrated.
- [ ] Re-run `python scripts/reasoning_report.py` and `python -m recon_ml.train` (from `ml/`) as real data accumulates; `train.py` enforces data-readiness and promotion gates and `serve.py` hot-reloads `ml/models/final.joblib` on atomic swaps.
