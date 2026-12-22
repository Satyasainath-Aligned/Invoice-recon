# Pre-Match Exception-Risk Model Evaluation

## Snapshot and decision

Evaluation used the local SQLite database after `sync_real_data.py --source all --limit 500` completed without `--reset` on 2026-12-22. The four public feeds accepted 500 NYC HPD, 480 Montgomery County, 380 College Station, and 500 Cook County invoices; the database contained 1,890 invoices at evaluation time. Reconciliation reported 1,759 matches and 133 active exceptions.

Both target variants were evaluated. Neither passed the existing promotion gate, so no model was promoted and no `final.joblib` was produced for this evaluation. The dashboard must therefore show **Model Not Deployed · Rule-based Only**. All score figures below are uncalibrated ranking values, not probabilities.

| Target | Positive invoices | Positive rate | Train (rows / positives) | Validation (rows / positives) | Holdout (rows / positives) | `valid_from` | `holdout_from` |
|---|---:|---:|---:|---:|---:|---|---|
| `any` | 128 | 6.77% | 798 / 104 | 98 / 7 | 994 / 17 | 2026-11-18 | 2026-11-28 |
| `high_impact` | 71 | 3.76% | 798 / 51 | 98 / 7 | 994 / 13 | 2026-11-18 | 2026-11-28 |

Splits use distinct event dates, keeping all invoices from the same date in one partition. Receipt dates are preferred; legacy rows fall back to `created_at`, then `due_date`.

## Validation leaderboard

Metrics are average precision (AP), recall, and precision at the configured 0.5 threshold. The rule baseline is shown separately.

| Target | Candidate | AP | Recall | Precision |
|---|---|---:|---:|---:|
| `any` | `random_forest` | 0.113 | 1.000 | 0.104 |
| `any` | `decision_tree` | 0.076 | 0.286 | 0.051 |
| `any` | `always_majority` | 0.071 | 0.000 | 0.000 |
| `any` | `logistic_regression` | 0.065 | 0.286 | 0.040 |
| `any` | rule baseline | — | 0.143 | 0.062 |
| `high_impact` | `logistic_regression` | 0.139 | 0.857 | 0.066 |
| `high_impact` | `random_forest` | 0.120 | 1.000 | 0.072 |
| `high_impact` | `decision_tree` | 0.081 | 1.000 | 0.080 |
| `high_impact` | `always_majority` | 0.071 | 0.000 | 0.000 |
| `high_impact` | rule baseline | — | 0.143 | 0.062 |

The rule baseline uses missing-PO status when available, otherwise the existing rolling vendor-exception rule. It is an evaluation comparator, not an input feature to the ML pipeline.

## Chronological cross-validation

Folds are grouped by event date. Average precision is reported only when a fold has usable labels.

| Target | Fold AP values | Mean AP | Std. dev. |
|---|---|---:|---:|
| `any` | 0.386, 0.279, 0.114, 0.145 | 0.231 | 0.109 |
| `high_impact` | skipped (training fold had one class), 0.424, 0.113, 0.247 | 0.261 | 0.128 |

## Holdout results and gate

| Target | Candidate | Model AP | Model precision | Model recall | Rule AP | Rule precision | Rule recall | Gate |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `any` | `random_forest` | 0.022 | 0.020 | 0.235 | 0.075 | 1.000 | 0.059 | **BLOCKED** |
| `high_impact` | `logistic_regression` | 0.073 | 0.091 | 0.615 | 0.089 | 1.000 | 0.077 | **BLOCKED** |

- `any`: model precision 0.020 was below the required 80% of rule precision (1.000).
- `high_impact`: model precision 0.091 was below the required 80% of rule precision (1.000).
- Both variants exceeded the minimum of 10 holdout positives and did not fall below rule-baseline recall. Precision comparison is the blocking promotion condition.

## Calibration

“Mean score” below is the mean model ranking output in each score band; it is **not** a probability. “Observed rate” is the fraction of positive labels in that band.

| Target | Score band | Rows | Mean score | Observed rate |
|---|---|---:|---:|---:|
| `any` | `(-0.001, 0.2]` | 0 | — | — |
| `any` | `(0.2, 0.4]` | 0 | — | — |
| `any` | `(0.4, 0.6]` | 994 | 0.483 | 0.017 |
| `any` | `(0.6, 0.8]` | 0 | — | — |
| `any` | `(0.8, 1.0]` | 0 | — | — |
| `high_impact` | `(-0.001, 0.2]` | 897 | 0.088 | 0.004 |
| `high_impact` | `(0.2, 0.4]` | 9 | 0.252 | 0.111 |
| `high_impact` | `(0.4, 0.6]` | 25 | 0.587 | 0.200 |
| `high_impact` | `(0.6, 0.8]` | 29 | 0.682 | 0.034 |
| `high_impact` | `(0.8, 1.0]` | 34 | 0.889 | 0.059 |

| Target | Brier score | Calibration |
|---|---:|---|
| `any` | 0.235 | Not calibrated |
| `high_impact` | 0.058 | Not calibrated |

The holdout evidence does not support calibrated-probability language. Scores must remain advisory rankings and must not be presented with a percent sign.

## Holdout recall by vendor and origin

Vendor rows below include groups with positive holdout labels; groups with no positive labels are `n/a` and omitted from the vendor table. Origins with no positive holdout labels are shown explicitly. These are small, source-specific groups and should not be treated as stable fairness estimates.

| Target | Vendor | Model recall | Rule recall |
|---|---|---:|---:|
| `any` | 7Afa - Brooklyn | 0.000 | 0.500 |
| `any` | Kite Logistics | 0.000 | 0.000 |
| `any` | Nova Traders | 0.000 | 0.000 |
| `any` | Orbit Foods | 1.000 | 0.000 |
| `any` | Util - Bronx | 1.000 | 0.000 |
| `any` | Util - Brooklyn | 0.000 | 0.000 |
| `any` | Util - Manhattan | 1.000 | 0.000 |
| `any` | Util - Staten Island | 1.000 | 0.000 |
| `any` | Zen Office | 0.000 | 0.000 |
| `high_impact` | 7Afa - Brooklyn | 1.000 | 0.500 |
| `high_impact` | Kite Logistics | 0.000 | 0.000 |
| `high_impact` | Nova Traders | 0.000 | 0.000 |
| `high_impact` | Util - Bronx | 1.000 | 0.000 |
| `high_impact` | Util - Brooklyn | 1.000 | 0.000 |
| `high_impact` | Util - Manhattan | 1.000 | 0.000 |
| `high_impact` | Util - Staten Island | 0.000 | 0.000 |
| `high_impact` | Zen Office | 0.000 | 0.000 |

| Target | Origin | Model recall | Rule recall |
|---|---|---:|---:|
| `any` | `college_station_tx` | n/a | n/a |
| `any` | `cook_county_il` | n/a | n/a |
| `any` | `nyc_hpd` | 0.333 | 0.111 |
| `any` | `unknown` | 0.125 | 0.000 |
| `high_impact` | `college_station_tx` | n/a | n/a |
| `high_impact` | `cook_county_il` | n/a | n/a |
| `high_impact` | `nyc_hpd` | 0.889 | 0.111 |
| `high_impact` | `unknown` | 0.000 | 0.000 |

## Metadata coverage

| Field | Missing | Missing rate |
|---|---:|---:|
| `has_po` | 1,410 / 1,890 | 74.6% |
| `line_count` | 910 / 1,890 | 48.1% |
| `origin` | 30 / 1,890 | 1.6% |
| `received_on` | 910 / 1,890 | 48.1% |
