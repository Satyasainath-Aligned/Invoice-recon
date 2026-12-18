import { PageResponse } from "../types/api";
import { IngestJobResult, Payment, PaymentCreatePayload } from "../types/payment";
import { apiRequest, buildQuery } from "./client";

export interface PaymentFilterParams {
  search?: string;
  paid_from?: string;
  paid_to?: string;
  limit?: number;
  offset?: number;
}

export const paymentsApi = {
  list(params: PaymentFilterParams = {}): Promise<PageResponse<Payment>> {
    return apiRequest<PageResponse<Payment>>(
      `/api/v1/payments${buildQuery(params as Record<string, string | number | undefined>)}`
    );
  },

  get(paymentId: string): Promise<Payment> {
    return apiRequest<Payment>(`/api/v1/payments/${encodeURIComponent(paymentId)}`);
  },

  create(payload: PaymentCreatePayload): Promise<Payment> {
    return apiRequest<Payment>("/api/v1/payments", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  upload(file: File): Promise<IngestJobResult> {
    const form = new FormData();
    form.append("file", file);
    return apiRequest<IngestJobResult>("/api/v1/payments/upload", {
      method: "POST",
      body: form,
    });
  },
};
