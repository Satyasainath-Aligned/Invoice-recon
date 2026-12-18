export interface ApiErrorDetail {
  field: string;
  problem: string;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: ApiErrorDetail[];
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  details: ApiErrorDetail[];

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = body.code;
    this.details = body.details ?? [];
  }
}

export interface PageResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  next_offset: number | null;
}
