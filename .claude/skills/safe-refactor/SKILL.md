---
name: safe-refactor
description: Refactor giữ nguyên hành vi — dùng khi cần dọn/tái cấu trúc code đang chạy, đặc biệt trước một feature lớn hoặc khi review yêu cầu tách module.
---

# safe-refactor

## Nguyên tắc

1. **Behavior-preserving first** — refactor và feature là 2 commit/task khác nhau,
   không trộn.
2. Risky refactor (đổi public contract, đổi state machine) → viết
   characterization test TRƯỚC, chốt hành vi hiện tại rồi mới sửa.
3. Preserve public contract: port signatures, API response shape, event schema.
   Buộc breaking → viết migration note + báo trước, không âm thầm đổi.
4. Mỗi bước refactor nhỏ + chạy `verify-change`; không big-bang.
5. Đụng `application/ports.py` hoặc event envelope = breaking change mặc định —
   dừng lại xin approval.

## Output

Report: gì đổi, gì KHÔNG đổi (contract giữ nguyên), test evidence trước/sau.
