# ADR-008: External write bắt buộc human approval

## Context
Autonomous coding không được tự ý commit/push/tạo PR/chạy lệnh phá hoại.

## Decision
Mọi external write đi qua `ApprovalRequest` (COMMIT, PUSH, CREATE_PR,
DANGEROUS_COMMAND, BREAKING_MIGRATION). Domain enforce: không vào `COMMITTING`
khi approval chưa `APPROVED`. Reject + feedback → repair task, không kết thúc run.

## Alternatives
- Auto-commit khi test xanh → mất quyền kiểm soát, vi phạm nguyên tắc HITL.
- Approve qua chat tự do → không audit được; cần structured approval record.

## Consequences
- Approval card trên cockpit phải đủ evidence: files, tests, review, diff stat.
- Policy có thể nới per-run (`require_commit_approval=false`) nhưng default là bật.
