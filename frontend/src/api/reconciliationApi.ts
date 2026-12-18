import {
  ManualMatchPayload,
  MatchType,
  ReconcileRun,
  ReconciliationMatch,
} from "../types/reconciliation";
import { apiRequest, buildQuery } from "./client";

export const reconciliationApi = {
  run(tolerance = 0.5): Promise<ReconcileRun> {
    return apiRequest<ReconcileRun>("/api/v1/reconcile/run", {
      method: "POST",
      body: JSON.stringify({ tolerance }),
    });
  },

  listRuns(): Promise<ReconcileRun[]> {
    return apiRequest<ReconcileRun[]>("/api/v1/reconcile/runs");
  },

  listMatches(matchType?: MatchType | ""): Promise<ReconciliationMatch[]> {
    return apiRequest<ReconciliationMatch[]>(
      `/api/v1/reconcile/matches${buildQuery({ match_type: matchType || undefined })}`
    );
  },

  manualMatch(payload: ManualMatchPayload): Promise<ReconciliationMatch> {
    return apiRequest<ReconciliationMatch>("/api/v1/reconcile/manual-match", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
