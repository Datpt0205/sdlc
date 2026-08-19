---
name: implement-task
description: Thực hiện MỘT implementation task đã trace về acceptance criteria của approved spec — dùng khi nhận task từ orchestrator hoặc implement một AC cụ thể. Không tự mở rộng scope.
---

# implement-task

Skill này KHÔNG viết spec. Input là task + acceptance_refs đã có.

## Workflow

1. Đọc task + acceptance criteria liên quan trong spec (`inputs/spec.md` của run
   hoặc spec path được giao).
2. Đọc file bị ảnh hưởng + pattern hiện có (tìm code tương tự để tái sử dụng).
3. Xác định layer/bounded context (chạy checklist của `architecture-guard` nếu
   chạm apps/api).
4. Implement thay đổi nhỏ nhất mà coherent — không gộp refactor không liên quan.
5. Thêm/cập nhật test cho từng AC touched.
6. Chạy targeted checks nhanh (test file liên quan, ruff trên file sửa).
7. Report: files changed, AC nào covered, unresolved issues.

## Cấm

- Silently broaden scope — thiếu thông tin thì dừng và hỏi, không invent requirement.
- Bỏ qua test "vì nhỏ".
- Sửa ngoài worktree được giao.
