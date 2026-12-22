export type InvoiceStatus = "open" | "matched" | "exception";

export interface Invoice {
  invoice_id: string;
  vendor_id: number;
  vendor: string;
  amount: number;
  due_date: string;
  status: InvoiceStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface InvoiceCreatePayload {
  invoice_id: string;
  vendor: string;
  amount: number;
  due_date: string;
  status?: InvoiceStatus;
  notes?: string | null;
}

export interface InvoiceUpdatePayload {
  status?: InvoiceStatus;
  amount?: number;
  notes?: string | null;
}

export interface VendorSummary {
  vendor_id: number;
  name: string;
  do_not_contact?: boolean;
  invoice_count: number;
  total_amount: number;
  open_count: number;
  matched_count: number;
  exception_count: number;
}
