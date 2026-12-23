import { apiRequest } from "./client";

export interface RagStatus {
  embedder: string;
  semantic: boolean;
  documents: number;
  by_kind: Record<string, number>;
  by_embedder: Record<string, number>;
  last_indexed_at: string | null;
  stale: boolean;
  in_memory_documents: number;
  last_result: { documents: number; embedded: number; removed: number; seconds: number } | null;
  last_error: string | null;
  embedder_warning: string | null;
}

export interface RagReindexResult {
  documents: number;
  embedded: number;
  removed: number;
  embedder: string;
  seconds: number;
}

export const ragApi = {
  status(): Promise<RagStatus> {
    return apiRequest<RagStatus>("/api/v1/rag/status");
  },
  reindex(full = false): Promise<RagReindexResult> {
    return apiRequest<RagReindexResult>("/api/v1/rag/reindex", {
      method: "POST",
      body: JSON.stringify({ full }),
    });
  },
};
