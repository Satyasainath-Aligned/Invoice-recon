import { apiRequest } from "./client";

export interface AssistantResponse {
  answer: string;
  sources: string[];
  confident: boolean;
  provider: string;
  tools: string[];
  redacted: string[];
  trace_id: string;
  model: string;
  prompt_version: string;
  cached: boolean;
  cost: number;
  latency_ms: number;
}

export interface AssistantHistoryItem {
  message_id: number;
  role: "user" | "assistant";
  content: string;
  meta: AssistantResponse | null;
  created_at: string;
}

export const assistantApi = {
  ask(question: string, k = 3): Promise<AssistantResponse> {
    return apiRequest<AssistantResponse>("/api/v1/assistant/ask", {
      method: "POST",
      body: JSON.stringify({ question, k }),
    });
  },
  history(limit = 50): Promise<AssistantHistoryItem[]> {
    return apiRequest<AssistantHistoryItem[]>(`/api/v1/assistant/history?limit=${limit}`);
  },
  clearHistory(): Promise<{ deleted: number }> {
    return apiRequest<{ deleted: number }>("/api/v1/assistant/history", {
      method: "DELETE",
    });
  },
};
