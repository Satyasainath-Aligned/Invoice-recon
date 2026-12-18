export type MatchType = "exact" | "normalised" | "manual" | "partial";
export type ExceptionCategory =
  | "missing_payment"
  | "unknown_reference"
  | "reference_format"
  | "value_mismatch"
  | "duplicate"
  | "name_mismatch";
export type ExceptionSeverity = "low" | "medium" | "high";
export type ExceptionStatus = "open" | "under_review" | "resolved" | "dismissed";

export interface ReconcileRun {
  run_id: number;
  triggered_by: number | null;
  started_at: string;
  finished_at: string | null;
  status: string;
  total_invoices: number;
  total_payments: number;
  matched_count: number;
  exception_count: number;
}

export interface ReconciliationMatch {
  match_id: number;
  run_id: number | null;
  invoice_id: string;
  payment_id: string;
  vendor: string;
  payer_name: string;
  invoice_amount: number;
  amount_paid: number;
  match_type: MatchType;
  matched_amount: number;
  confidence: number;
  created_by: number | null;
  created_at: string;
}

export interface ExceptionItem {
  exception_id: number;
  run_id: number | null;
  category: ExceptionCategory;
  severity: ExceptionSeverity;
  status: ExceptionStatus;
  invoice_id: string | null;
  payment_id: string | null;
  detail: string;
  resolution_note: string | null;
  assigned_to: number | null;
  resolved_by: number | null;
  resolved_at: string | null;
  created_at: string;
}

export interface ExceptionUpdatePayload {
  status: "under_review" | "resolved" | "dismissed";
  resolution_note?: string | null;
  mark_invoice_matched?: boolean;
}

export interface ManualMatchPayload {
  invoice_id: string;
  payment_id: string;
  note?: string | null;
}
