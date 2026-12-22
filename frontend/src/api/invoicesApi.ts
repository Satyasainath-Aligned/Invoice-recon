import { PageResponse } from "../types/api";
import {
  Invoice,
  InvoiceCreatePayload,
  InvoiceStatus,
  InvoiceUpdatePayload,
  VendorSummary,
} from "../types/invoice";
import { IngestJobResult } from "../types/payment";
import { apiRequest, buildQuery } from "./client";

export interface InvoiceFilterParams {
  status?: InvoiceStatus | "";
  vendor?: string;
  search?: string;
  due_from?: string;
  due_to?: string;
  limit?: number;
  offset?: number;
}

export const invoicesApi = {
  list(params: InvoiceFilterParams = {}): Promise<PageResponse<Invoice>> {
    return apiRequest<PageResponse<Invoice>>(
      `/api/v1/invoices${buildQuery(params as Record<string, string | number | undefined>)}`
    );
  },

  get(invoiceId: string): Promise<Invoice> {
    return apiRequest<Invoice>(`/api/v1/invoices/${encodeURIComponent(invoiceId)}`);
  },

  create(payload: InvoiceCreatePayload): Promise<Invoice> {
    return apiRequest<Invoice>("/api/v1/invoices", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  update(invoiceId: string, payload: InvoiceUpdatePayload): Promise<Invoice> {
    return apiRequest<Invoice>(`/api/v1/invoices/${encodeURIComponent(invoiceId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  upload(file: File): Promise<IngestJobResult> {
    const form = new FormData();
    form.append("file", file);
    return apiRequest<IngestJobResult>("/api/v1/invoices/upload", {
      method: "POST",
      body: form,
    });
  },

  listVendors(): Promise<VendorSummary[]> {
    return apiRequest<VendorSummary[]>("/api/v1/vendors");
  },

  updateVendor(vendorId: number, doNotContact: boolean): Promise<VendorSummary> {
    return apiRequest<VendorSummary>(`/api/v1/vendors/${vendorId}`, {
      method: "PATCH",
      body: JSON.stringify({ do_not_contact: doNotContact }),
    });
  },
};
