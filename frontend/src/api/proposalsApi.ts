import { apiRequest, buildQuery } from "./client";

export type ProposalType = "resolve_exception" | "manual_match" | "vendor_followup";
export type ProposalStatus = "pending" | "approved" | "rejected";

export interface ProposalWarning {
  code: string;
  message: string;
  blocking: boolean;
}

export interface Proposal {
  proposal_id: number;
  proposal_type: ProposalType;
  status: ProposalStatus;
  target_entity_type: string;
  target_entity_id: string;
  payload: Record<string, unknown>;
  rationale: string;
  created_by_agent: string;
  reviewed_by: number | null;
  reviewed_by_username: string | null;
  reviewed_at: string | null;
  created_at: string;
  warnings: ProposalWarning[];
  can_approve: boolean;
  impact: string;
  redacted_kinds: string[];
  outcome: string | null;
}

export interface ProposalSummary {
  pending: number;
  approved: number;
  rejected: number;
  blocked_pending: number;
  oldest_pending_at: string | null;
}

export const proposalsApi = {
  list(params: { status?: ProposalStatus; proposal_type?: ProposalType } = {}): Promise<Proposal[]> {
    return apiRequest<Proposal[]>(
      `/api/v1/proposals${buildQuery(params as Record<string, string | undefined>)}`
    );
  },

  summary(): Promise<ProposalSummary> {
    return apiRequest<ProposalSummary>("/api/v1/proposals/summary");
  },

  approve(proposalId: number, note?: string): Promise<Proposal> {
    return apiRequest<Proposal>(`/api/v1/proposals/${proposalId}/approve`, {
      method: "POST",
      body: JSON.stringify({ note: note?.trim() || null }),
    });
  },

  reject(proposalId: number, note?: string): Promise<Proposal> {
    return apiRequest<Proposal>(`/api/v1/proposals/${proposalId}/reject`, {
      method: "POST",
      body: JSON.stringify({ note: note?.trim() || null }),
    });
  },
};
