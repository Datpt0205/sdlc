// Kiểu dữ liệu khớp schemas.py của backend — không tự chế field.

export interface RunSummary {
  id: string;
  run_title: string | null;
  repository_path: string;
  base_branch: string;
  branch_name: string | null;
  phase: string;
  status: RunStatus;
  model_profile: string;
  error_code: string | null;
  blocked_reason: string | null;
  commit_sha: string | null;
  created_at: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export type RunStatus =
  | "PENDING"
  | "RUNNING"
  | "AWAITING_APPROVAL"
  | "BLOCKED"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED";

export interface PlanItem {
  id: string;
  title: string;
  acceptance_refs: string[];
  status: string;
}

export interface AcceptanceItem {
  acceptance_ref: string;
  text: string;
  implementation_status: string;
  test_status: string;
  review_status: string;
}

export interface Approval {
  id: string;
  run_id: string;
  action: string;
  status: "PENDING" | "APPROVED" | "REJECTED";
  request_payload: Record<string, unknown>;
  requested_at: string | null;
  resolved_at: string | null;
  resolution_feedback: string | null;
}

export interface RunDetail {
  run: RunSummary;
  worktree_path: string | null;
  spec_sha256: string;
  figma_url: string | null;
  github_context_url: string | null;
  repair_loops_used: number;
  verification_passed: boolean;
  plan_items: PlanItem[];
  acceptance: AcceptanceItem[];
  approvals: Approval[];
  last_sequence: number;
}

export interface RunEvent {
  event_id: string;
  run_id: string;
  sequence: number;
  timestamp: string;
  type: string;
  source: string;
  actor_type: string;
  actor_id: string;
  payload: Record<string, unknown>;
}

export interface DiffView {
  files: { path: string; change_type: string }[];
  additions: number;
  deletions: number;
  text: string;
}

export interface CreateRunRequest {
  repository_path: string;
  base_branch: string;
  spec_path: string;
  run_title?: string | null;
  figma_url?: string | null;
  github_context_url?: string | null;
  require_commit_approval?: boolean;
  create_isolated_worktree?: boolean;
  run_tests?: boolean;
  execution_budget?: {
    max_coding_turns?: number;
    max_repair_loops?: number;
    max_runtime_minutes?: number;
  };
}
