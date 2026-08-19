# ADR-006: Approved spec là external input contract

## Context
Platform là implementation control plane, không phải SDLC/BA tool. Nguy cơ lớn nhất
là scope creep quay lại spec authoring.

## Decision
Run bắt buộc `spec_path` trỏ tới Markdown có ≥1 Acceptance Criteria (`AC-xx`).
Spec được copy + SHA-256 vào `inputs/spec.md` của run workspace (immutable, audit).
Spec thiếu → run `BLOCKED`, chờ human bổ sung — hệ thống KHÔNG invent requirement.

## Alternatives
- Cho phép nhập mô tả tự do thay spec → biến platform thành BA, mất traceability.
- Tích hợp Spec Kit/BMAD → xem ADR-011.

## Consequences
- Mọi implementation task trace về acceptance_refs; cockpit show coverage.
- Upstream tool nào sinh spec cũng được, miễn normalize về Markdown format chuẩn.
