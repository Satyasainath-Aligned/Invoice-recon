import { AuditLogItem, DashboardAging, DashboardCharts, DashboardSummary } from "../types/dashboard";
import { apiRequest, buildQuery } from "./client";

export const dashboardApi = {
  summary(): Promise<DashboardSummary> {
    return apiRequest<DashboardSummary>("/api/v1/dashboard/summary");
  },

  charts(): Promise<DashboardCharts> {
    return apiRequest<DashboardCharts>("/api/v1/dashboard/charts");
  },

  aging(asOf?: string): Promise<DashboardAging> {
    return apiRequest<DashboardAging>(`/api/v1/dashboard/aging${buildQuery({ as_of: asOf })}`);
  },

  recentActivity(limit = 10): Promise<AuditLogItem[]> {
    return apiRequest<AuditLogItem[]>(`/api/v1/dashboard/recent-activity${buildQuery({ limit })}`);
  },

  auditLogs(limit = 50, offset = 0): Promise<AuditLogItem[]> {
    return apiRequest<AuditLogItem[]>(`/api/v1/dashboard/audit-logs${buildQuery({ limit, offset })}`);
  },
};
