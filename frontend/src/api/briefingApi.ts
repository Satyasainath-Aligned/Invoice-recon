import { apiRequest } from "./client";

export interface DailyBriefing {
  headline: string;
  highlights: string[];
  risks: string[];
  recommended_actions: string[];
  generated_at: string;
}

export const briefingApi = {
  daily(): Promise<DailyBriefing> {
    return apiRequest<DailyBriefing>("/api/v1/briefing/daily");
  },
};
