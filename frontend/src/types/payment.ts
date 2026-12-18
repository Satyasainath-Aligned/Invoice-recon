export interface Payment {
  payment_id: string;
  invoice_ref: string;
  payer_name: string;
  amount_paid: number;
  paid_on: string;
  source_file: string | null;
  created_at: string;
}

export interface PaymentCreatePayload {
  payment_id: string;
  invoice_ref: string;
  payer_name: string;
  amount_paid: number;
  paid_on: string;
  source_file?: string | null;
}

export interface IngestJobResult {
  batch_id: string;
  source_type: "invoice" | "payment";
  filename: string;
  total_rows: number;
  cleaned_rows: number;
  accepted_rows: number;
  quarantined_rows: number;
  upserted_rows: number;
  table_errors: string[];
}

export type QuarantineStatus = "pending" | "reprocessed" | "discarded";

export interface QuarantineRecord {
  quarantine_id: number;
  source_type: "invoice" | "payment";
  batch_id: string;
  raw_payload: Record<string, unknown>;
  errors: string;
  status: QuarantineStatus;
  created_at: string;
}

export interface PipelineStatus {
  vendors_count: number;
  invoices_count: number;
  payments_count: number;
  quarantine_pending: number;
  quarantine_reprocessed: number;
  quarantine_discarded: number;
}
