# Data Contracts & Cleaning Rules

## Invoice Cleaning (`cleaning_service.py`)
Before validation, raw CSV/JSON invoice rows are normalized:
1. Trim whitespace on `invoice_id`, `vendor`, `status`, and `due_date`.
2. Normalize `status` to lowercase (`OPEN` -> `open`, `Matched` -> `matched`).
3. Collapse repeated internal spaces in `vendor` (`Acme  Supplies` -> `Acme Supplies`).
4. Strip currency symbols and thousands separators from `amount` (`₹1,969.26` -> `1969.26`, `$1,200.50` -> `1200.50`).
5. Parse `DD/MM/YYYY` or `YYYY-MM-DD` dates into ISO `YYYY-MM-DD`.
6. If `exported_at` or `updated_at` is present, keep only the newest record per `invoice_id`.

## Invoice Contract (`contract_service.py`)
- **Row-level rules (Pydantic):**
  - `invoice_id`: matches `^INV-\d{3,6}$` (standardized `INV-001` etc.)
  - `vendor`: 1–100 non-empty characters
  - `amount`: finite number `>= 0`
  - `due_date`: date between `2026-01-01` and `2028-12-31`
  - `status`: one of `open`, `matched`, `exception` (defaults to `open` if omitted)
- **Table-level rules (Pandera / batch checks):**
  - Required columns present (`invoice_id`, `vendor`, `amount`, `due_date`)
  - No duplicate `invoice_id` within the accepted batch
- **Quarantine:** Any row failing row-level validation is saved to `quarantine_records` (`source_type='invoice'`, `status='pending'`) with semicolon-joined field error descriptions.

## Bank Payment Contract (`contract_service.py`)
- **Row-level rules:**
  - `payment_id`: 1–20 non-empty characters (e.g., `P-001`)
  - `invoice_ref`: 1–50 non-empty characters (intentionally flexible so messy bank refs are ingested and flagged during reconciliation)
  - `payer_name`: 1–100 non-empty characters
  - `amount_paid`: finite number `>= 0`
  - `paid_on`: valid date
- **Table-level rules:** No duplicate `payment_id` within the accepted batch.
