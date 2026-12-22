import { ReconcileRun } from "./reconciliation";

export interface DashboardSummary {
  total_invoices: number;
  total_payments: number;
  total_invoiced_amount: number;
  total_payments_amount: number;
  matched_invoices: number;
  open_invoices: number;
  exception_invoices: number;
  match_rate_percent: number;
  open_exposure_amount: number;
  active_exceptions_count: number;
  high_severity_exceptions: number;
  medium_severity_exceptions: number;
  low_severity_exceptions: number;
  quarantine_pending_count: number;
  last_run: ReconcileRun | null;
}

export interface StatusBreakdownItem {
  status: string;
  count: number;
  amount: number;
}

export interface ExceptionBreakdownItem {
  category: string;
  open_count: number;
  total_count: number;
}

export interface TopVendorItem {
  vendor: string;
  invoice_count: number;
  total_amount: number;
  matched_count: number;
  match_rate_percent: number;
}

export interface DashboardCharts {
  invoice_status_breakdown: StatusBreakdownItem[];
  exception_category_breakdown: ExceptionBreakdownItem[];
  top_vendors: TopVendorItem[];
}

export interface AgingBucket {
  label: string;
  count: number;
  amount: number;
  invoice_ids: string[];
}

export interface DashboardAging {
  as_of: string;
  total_unpaid_count: number;
  total_unpaid_amount: number;
  over_90_count: number;
  buckets: AgingBucket[];
}

export interface AuditLogItem {
  log_id: number;
  user_id: number | null;
  actor_username: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  summary: string;
  created_at: string;
}
