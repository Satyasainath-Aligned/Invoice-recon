import {
  ExceptionCategory,
  ExceptionItem,
  ExceptionSeverity,
  ExceptionStatus,
  ExceptionUpdatePayload,
} from "../types/reconciliation";
import { API_BASE_URL, apiRequest, buildQuery, getStoredToken } from "./client";

export interface ExceptionFilterParams {
  status?: ExceptionStatus | "";
  category?: ExceptionCategory | "";
  severity?: ExceptionSeverity | "";
  search?: string;
}

export const exceptionsApi = {
  list(params: ExceptionFilterParams = {}): Promise<ExceptionItem[]> {
    return apiRequest<ExceptionItem[]>(
      `/api/v1/exceptions${buildQuery(params as Record<string, string | undefined>)}`
    );
  },

  update(exceptionId: number, payload: ExceptionUpdatePayload): Promise<ExceptionItem> {
    return apiRequest<ExceptionItem>(`/api/v1/exceptions/${exceptionId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  async downloadExport(
    format: "csv" | "json",
    params: { status?: ExceptionStatus | ""; category?: ExceptionCategory | "" } = {}
  ): Promise<void> {
    const qs = buildQuery({ format, ...params });
    const token = getStoredToken();
    const res = await fetch(`${API_BASE_URL}/api/v1/exceptions/export${qs}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new Error(`Export failed (${res.status})`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `exceptions.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
