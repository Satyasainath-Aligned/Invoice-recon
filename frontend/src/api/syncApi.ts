import { apiRequest } from "./client";

export interface SyncSummary {
  trigger: string;
  fetched_invoices: number;
  fetched_payments: number;
  upserted_invoices: number;
  upserted_payments: number;
  quarantined_rows: number;
  run_id: number;
  matched_count: number;
  exception_count: number;
}

export interface SyncStatus {
  source: string;
  enabled: boolean;
  interval_hours: number;
  default_limit: number;
  running: boolean;
  last_run_at: string | null;
  last_status: string;
  last_summary: SyncSummary | null;
  last_error: string | null;
  next_run_at: string | null;
}

export const syncApi = {
  status(): Promise<SyncStatus> {
    return apiRequest<SyncStatus>("/api/v1/sync/status");
  },
  run(limit?: number): Promise<SyncStatus> {
    return apiRequest<SyncStatus>("/api/v1/sync/run", {
      method: "POST",
      body: JSON.stringify(limit ? { limit } : {}),
    });
  },
};
