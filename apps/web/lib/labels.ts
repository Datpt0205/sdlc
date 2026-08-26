// Nhãn tiếng Việt cho operator (rule frontend.md). Một nơi duy nhất định nghĩa,
// mọi màn hình đọc từ đây để không lệch chữ giữa các trang.

import type { RunStatus } from "./types";

const STATUS_LABEL: Record<RunStatus, string> = {
  PENDING: "Chờ khởi động",
  RUNNING: "Đang chạy",
  AWAITING_APPROVAL: "Chờ duyệt",
  BLOCKED: "Bị chặn",
  COMPLETED: "Hoàn tất",
  FAILED: "Thất bại",
  CANCELLED: "Đã huỷ",
};

const PHASE_LABEL: Record<string, string> = {
  CREATED: "Vừa tạo",
  PREFLIGHT: "Preflight",
  INPUT_VALIDATING: "Kiểm tra spec",
  INPUT_READY: "Spec hợp lệ",
  CONTEXT_GATHERING: "Đọc codebase",
  PLANNING: "Lập plan",
  PLAN_READY: "Plan xong",
  CODING: "Đang code",
  VERIFYING: "Chạy tests",
  REPAIRING: "Sửa lỗi",
  REVIEWING: "Review",
  AWAITING_APPROVAL: "Chờ duyệt",
  COMMITTING: "Commit",
  COMPLETED: "Hoàn tất",
  FAILED: "Thất bại",
  CANCELLED: "Đã huỷ",
  BLOCKED: "Bị chặn",
};

export function statusLabel(status: RunStatus): string {
  return STATUS_LABEL[status] ?? status;
}

export function phaseLabel(phase: string): string {
  return PHASE_LABEL[phase] ?? phase;
}
