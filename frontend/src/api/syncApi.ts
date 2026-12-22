import { apiRequest } from "./client";

export interface SyncSourceInfo {
  id: string;
  label: string;
  dataset: string;
  description: string;
}

export interface SyncSummary {
  trigger: string;
  sources: string[];
  fetched_invoices: number;
  fetched_payments: number;
  upserted_invoices: number;
  upserted_payments: number;
  quarantined_rows: number;
  run_id: number;
  matched_count: number;
  exception_count: number;
  since?: string | null;
}

export interface SyncStatus {
  source: string;
  enabled: boolean;
  interval_hours: number;
  default_limit: number;
  enabled_sources: string[];
  available_sources: SyncSourceInfo[];
  running: boolean;
  last_run_at: string | null;
  last_status: string;
  last_summary: SyncSummary | null;
  last_error: string | null;
  next_run_at: string | null;
  consecutive_failures?: number;
  synced_through?: string | null;
}

export const syncApi = {
  status(): Promise<SyncStatus> {
    return apiRequest<SyncStatus>("/api/v1/sync/status");
  },
  run(source = "all", limit?: number): Promise<SyncStatus> {
    return apiRequest<SyncStatus>("/api/v1/sync/run", {
      method: "POST",
      body: JSON.stringify(limit ? { source, limit } : { source }),
    });
  },
};
