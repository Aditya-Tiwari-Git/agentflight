import type { Branches, Checkpoints, Comparison, ReplayJob, ReplayResult, RegressionResult, RunList, Timeline } from "./types";
const base = (process.env.NEXT_PUBLIC_AGENTFLIGHT_API_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${base}${path}`, { ...init, headers: { "Content-Type": "application/json", ...init?.headers }, cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: { code?: string } | string } | null;
    const detail = typeof body?.detail === "string" ? body.detail : body?.detail?.code;
    throw new Error(detail || `API request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}
export const api = {
  listRuns: () => request<RunList>("/runs?limit=100"),
  timeline: (id: string) => request<Timeline>(`/runs/${encodeURIComponent(id)}/timeline?limit=500`),
  checkpoints: (id: string) => request<Checkpoints>(`/runs/${encodeURIComponent(id)}/checkpoints?limit=500`),
  branches: (id: string) => request<Branches>(`/runs/${encodeURIComponent(id)}/branches`),
  createDemoRun: () => request<{ id: string; event_count: number } & Record<string, unknown>>("/demo/runs", { method: "POST", body: JSON.stringify({ customer_id: "C-104", question: "What is my latest invoice's payment status?" }) }),
  replay: (id: string, branchId: string, checkpointId?: string) => request<ReplayResult>(`/runs/${encodeURIComponent(id)}/replays`, { method: "POST", body: JSON.stringify({ branch_id: branchId, checkpoint_id: checkpointId || null }) }),
  fork: (id: string, body: { checkpoint_id: string; replacement: { id: string; issued_at: string; payment_status: "paid" | "pending" | "failed"; total: number }[] }) => request<{ run_id: string; branch_id: string; job_id: string; status: string; mode: string; fork_checkpoint_id: string }>(`/runs/${encodeURIComponent(id)}/branches`, { method: "POST", body: JSON.stringify(body) }),
  job: (id: string) => request<ReplayJob>(`/jobs/${encodeURIComponent(id)}`),
  compare: (runId: string, left: string, right: string) => request<Comparison>(`/runs/${encodeURIComponent(runId)}/compare?left_branch_id=${encodeURIComponent(left)}&right_branch_id=${encodeURIComponent(right)}`),
  exportBranch: (runId: string, branchId: string) => request<{ sanitized: boolean; redaction_applied: boolean; fixture: Record<string, unknown> }>(`/runs/${encodeURIComponent(runId)}/branches/${encodeURIComponent(branchId)}/fixture`),
  regression: () => request<RegressionResult>("/demo/regression", { method: "POST", body: "{}" }),
};
export const apiBase = base;
