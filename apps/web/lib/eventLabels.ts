// Nhãn + phân nhóm cho RunEvent — một nguồn duy nhất cho timeline của cockpit
// và trace feed của dashboard, để hai chỗ không lệch chữ.

import { phaseLabel } from "./labels";

export const EVENT_LABELS: Record<string, string> = {
  "run.created": "Run được tạo",
  "run.started": "Run bắt đầu",
  "run.phase_changed": "Chuyển phase",
  "run.completed": "Run hoàn tất",
  "run.failed": "Run thất bại",
  "run.blocked": "Run bị chặn — cần input",
  "run.cancelled": "Run bị huỷ",
  "plan.created": "Lập implementation plan",
  "plan.updated": "Cập nhật plan",
  "artifact.created": "Tạo artifact",
  "capabilities.attached": "Gắn skill/subagent/MCP cho session",
  "mcp.tool_started": "Đọc external context",
  "mcp.tool_completed": "External context sẵn sàng",
  "mcp.tool_failed": "External context lỗi (bỏ qua)",
  "filesystem.changed": "File thay đổi",
  "coding.session_started": "Coding session bắt đầu",
  "coding.message": "Coding agent nói",
  "coding.tool_started": "Tool chạy",
  "coding.tool_completed": "Tool xong",
  "coding.subagent_started": "Subagent bắt đầu",
  "coding.subagent_completed": "Subagent xong",
  "coding.retry": "Retry API",
  "coding.usage": "Usage / chi phí",
  "coding.session_completed": "Coding session kết thúc",
  "git.worktree_created": "Tạo worktree cô lập",
  "git.diff_updated": "Diff cập nhật",
  "git.commit_requested": "Chuẩn bị commit",
  "git.commit_completed": "Commit xong",
  "git.push_requested": "Chuẩn bị push lên remote",
  "git.push_completed": "Push xong",
  "github.pr_requested": "Chuẩn bị tạo pull request",
  "github.pr_created": "Pull request đã tạo",
  "test.started": "Chạy tests",
  "test.completed": "Tests xanh",
  "test.failed": "Tests đỏ",
  "review.started": "Review bắt đầu",
  "review.completed": "Review xong",
  "approval.requested": "Chờ human duyệt",
  "approval.approved": "Human đã duyệt",
  "approval.rejected": "Human từ chối",
  "budget.exceeded": "Vượt budget — dừng run",
  "error.raised": "Lỗi",
};

export function eventLabel(type: string): string {
  return EVENT_LABELS[type] ?? type;
}

/** Nhóm màu cho viền trái — cùng quy ước ở timeline và trace feed. */
export function eventClass(type: string): string {
  if (type.startsWith("git.") || type.startsWith("github.")) return "git";
  if (type === "budget.exceeded") return "error";
  if (type.startsWith("coding.") || type === "filesystem.changed") return "coding";
  if (type.startsWith("test.")) return "test";
  if (type.startsWith("approval.")) return "approval";
  if (type.includes("failed") || type === "error.raised" || type === "run.blocked")
    return "error";
  return "system";
}

/** Một dòng tóm tắt ngắn cho trace feed (không phải chain-of-thought). */
export function eventSummary(type: string, payload: Record<string, unknown>): string {
  switch (type) {
    case "run.phase_changed":
      return payload.phase ? phaseLabel(String(payload.phase)) : "";
    case "coding.tool_started":
    case "coding.tool_completed":
      return [payload.tool, payload.summary].filter(Boolean).join(" — ");
    case "coding.message":
      return String(payload.text ?? "");
    case "filesystem.changed":
      return `${String(payload.operation ?? "")} ${String(payload.path ?? "")}`.trim();
    case "git.commit_completed":
      return String(payload.sha ?? "").slice(0, 10);
    case "github.pr_created":
      return String(payload.url ?? "");
    case "test.completed":
    case "test.failed": {
      const kind = payload.kind === "baseline" ? "baseline · " : "";
      return kind + String(payload.summary ?? "");
    }
    case "review.completed":
      return `${String(payload.reviewer ?? "")}: ${String(payload.status ?? "")}`;
    case "approval.requested":
      return `${String(payload.action ?? "")} — ${String(payload.files ?? "?")} files`;
    case "capabilities.attached":
      return [
        ...((payload.skills as string[]) ?? []),
        ...((payload.agents as string[]) ?? []),
        ...((payload.mcp_servers as string[]) ?? []),
      ].join(", ");
    case "run.failed":
      return String(payload.error_code ?? "");
    case "run.blocked":
      return String(payload.reason ?? "");
    default:
      return "";
  }
}
