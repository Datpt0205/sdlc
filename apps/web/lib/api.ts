// Mọi API call đi qua module này (rule frontend.md).

import type {
  Approval,
  CreateRunRequest,
  DiffView,
  RunDetail,
  RunSummary,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // giữ statusText
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  listRuns: () => request<RunSummary[]>("/api/runs"),
  getRun: (id: string) => request<RunDetail>(`/api/runs/${id}`),
  getDiff: (id: string) => request<DiffView>(`/api/runs/${id}/diff`),
  createRun: (body: CreateRunRequest) =>
    request<RunSummary>("/api/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  cancelRun: (id: string) =>
    request<RunSummary>(`/api/runs/${id}/cancel`, { method: "POST" }),
  resolveApproval: (
    runId: string,
    approvalId: string,
    decision: "approve" | "reject",
    feedback?: string,
  ) =>
    request<Approval>(`/api/runs/${runId}/approvals/${approvalId}`, {
      method: "POST",
      body: JSON.stringify({ decision, feedback: feedback ?? null }),
    }),
  resolveInputs: (runId: string, specPath: string | null) =>
    request<RunSummary>(`/api/runs/${runId}/inputs`, {
      method: "POST",
      body: JSON.stringify({ spec_path: specPath }),
    }),
};

export function eventStreamUrl(runId: string, after: number): string {
  return `${API_BASE}/api/runs/${runId}/events?after=${after}`;
}
