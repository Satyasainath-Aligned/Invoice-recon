import { PipelineStatus, QuarantineRecord, QuarantineStatus } from "../types/payment";
import { apiRequest, buildQuery } from "./client";

export const pipelineApi = {
  status(): Promise<PipelineStatus> {
    return apiRequest<PipelineStatus>("/api/v1/pipeline/status");
  },

  listQuarantine(params: {
    status?: QuarantineStatus | "";
    source_type?: "invoice" | "payment" | "";
  } = {}): Promise<QuarantineRecord[]> {
    return apiRequest<QuarantineRecord[]>(
      `/api/v1/pipeline/quarantine${buildQuery(params)}`
    );
  },

  reprocess(quarantineId: number, payload: Record<string, unknown>): Promise<QuarantineRecord> {
    return apiRequest<QuarantineRecord>(
      `/api/v1/pipeline/quarantine/${quarantineId}/reprocess`,
      {
        method: "POST",
        body: JSON.stringify({ payload }),
      }
    );
  },

  discard(quarantineId: number): Promise<QuarantineRecord> {
    return apiRequest<QuarantineRecord>(
      `/api/v1/pipeline/quarantine/${quarantineId}/discard`,
      {
        method: "POST",
      }
    );
  },
};
