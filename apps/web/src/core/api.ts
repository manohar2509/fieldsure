import type { components } from "../api/schema.gen";

export type JobSummary = components["schemas"]["JobSummary"];
export type JobContext = components["schemas"]["JobContext"];
export type DraftView = components["schemas"]["DraftView"];
export type DraftLine = components["schemas"]["DraftLine"];

// Core's error body (docs/api.md). Routes answer 401 and 403 with FastAPI's `{detail}` instead.
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null,
    message: string,
  ) {
    super(message);
  }
}

export interface Api {
  listJobs(): Promise<JobSummary[]>;
  getJob(workOrderId: string): Promise<JobContext>;
  getDraft(draftId: string): Promise<DraftView>;
}

export function createApi(token: string, fetchFn: typeof fetch = fetch): Api {
  async function get<T>(path: string): Promise<T> {
    const response = await fetchFn(`/v1${path}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) {
      const body = (await response.json().catch(() => ({}))) as {
        code?: string;
        message?: string;
        detail?: string;
      };
      throw new ApiError(
        response.status,
        body.code ?? null,
        body.message ?? body.detail ?? response.statusText,
      );
    }
    return (await response.json()) as T;
  }

  return {
    listJobs: () => get("/jobs"),
    getJob: (id) => get(`/jobs/${encodeURIComponent(id)}`),
    getDraft: (id) => get(`/drafts/${encodeURIComponent(id)}`),
  };
}
