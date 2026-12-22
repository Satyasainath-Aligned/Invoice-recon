import { apiRequest } from "./client";

export interface EvaluationSummary {
  holdout_avg_precision: number;
  holdout_precision: number;
  holdout_recall: number;
  rule_avg_precision: number;
  rule_precision: number;
  rule_recall: number;
  brier: number;
  calibrated: boolean;
}

export interface RiskModelStatus {
  deployed: boolean;
  model_path: string;
  model: string | null;
  threshold: number;
  trained_at: string | null;
  calibrated: boolean;
  score_warning: string | null;
  target_mode?: string | null;
  evaluation_summary?: EvaluationSummary | null;
}

export interface RiskScoreRequest {
  vendor: string;
  amount: number;
  line_count?: number;
  has_po?: 0 | 1;
  days_to_due?: number;
  origin?: string;
}

export interface RiskScore {
  score: number;
  flag: boolean;
  model: string;
  threshold: number;
  calibrated: boolean;
  score_warning: string | null;
}

export const scoringApi = {
  status(): Promise<RiskModelStatus> {
    return apiRequest<RiskModelStatus>("/api/v1/invoices/score/status");
  },

  score(payload: RiskScoreRequest): Promise<RiskScore> {
    return apiRequest<RiskScore>("/api/v1/invoices/score", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
