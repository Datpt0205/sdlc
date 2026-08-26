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
  pushed: boolean;
  pull_request_url: string | null;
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

export interface SpecSummary {
  path: string;
  filename: string;
  title: string;
  acceptance_count: number;
  ready: boolean;
}

export interface RunDefaults {
  repository_path: string;
  base_branch: string;
  specs: SpecSummary[];
}

export interface RecentEvent {
  run_id: string;
  run_title: string | null;
  sequence: number;
  timestamp: string;
  type: string;
  actor_id: string;
  payload: Record<string, unknown>;
}

export interface Overview {
  total: number;
  running: number;
  awaiting_approval: number;
  blocked: number;
  completed: number;
  failed: number;
  usage: {
    input_tokens: number;
    output_tokens: number;
    cost_usd: number;
    coding_sessions: number;
  };
  recent_events: RecentEvent[];
}

export interface Capability {
  kind: "skill" | "agent" | "mcp_server";
  name: string;
  description: string;
  requires_env: string[];
  env_ready: boolean;
}

export interface CapabilitySelection {
  skills: string[];
  agents: string[];
  mcp_servers: string[];
}

export interface InstallCapabilityRequest {
  kind: "skill" | "agent";
  filename: string;
  content_base64: string;
  overwrite: boolean;
}

export interface RunDetail {
  run: RunSummary;
  worktree_path: string | null;
  spec_sha256: string;
  figma_url: string | null;
  github_context_url: string | null;
  capabilities: CapabilitySelection;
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

export interface RunMetrics {
  run_id: string;
  run_title: string | null;
  status: string;
  phase: string;
  duration_seconds: number | null;
  main_agent_tasks: number;
  subagent_runs: number;
  coding_sessions: number;
  coding_turns: number;
  tool_calls: number;
  mcp_calls: number;
  files_changed: number;
  tests_run: number;
  tests_passed: number;
  repair_loops: number;
  acceptance_total: number;
  acceptance_covered: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
  cost_usd: number;
  events_total: number;
}

export interface RunComparison {
  a: RunMetrics;
  b: RunMetrics;
}

export interface RunArtifact {
  kind: string;
  path: string;
  relative_path: string;
  size_bytes: number;
  created_at: string;
}

export interface CodingSession {
  session_index: number;
  provider: string;
  is_repair: boolean;
  started_at: string;
  completed_at: string | null;
  success: boolean | null;
  turns: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  error: string | null;
}

export interface RetentionReport {
  cutoff: string;
  runs_purged: number;
  events_archived: number;
  archive_paths: string[];
}

export interface CreateRunRequest {
  repository_path: string;
  base_branch: string;
  spec_path: string;
  run_title?: string | null;
  figma_url?: string | null;
  github_context_url?: string | null;
  capabilities?: CapabilitySelection;
  require_commit_approval?: boolean;
  allow_github_write?: boolean;
  create_isolated_worktree?: boolean;
  run_tests?: boolean;
  test_command?: string;
  execution_budget?: {
    max_coding_turns?: number;
    max_repair_loops?: number;
    max_runtime_minutes?: number;
    max_subagents?: number;
    max_model_budget_usd?: number | null;
  };
}
