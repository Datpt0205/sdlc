# ADR-012: Reviewer agents mặc định read-only

## Context
Reviewer (architecture/test/code) mà tự sửa code sẽ trộn lẫn trách nhiệm
tìm-lỗi và sửa-lỗi, mất audit trail.

## Decision
Mọi reviewer subagent read-only với source. Finding trả về structured contract
`{status: pass|warning|block, findings: [{severity, title, evidence,
recommended_action}]}`. Sửa lỗi = Main Agent tạo explicit repair task giao
Coding Executor, đi lại vòng verify.

## Alternatives
- Reviewer tự fix → nhanh hơn nhưng không phân biệt được ai đổi gì vì sao;
  repair không đi qua verify loop.

## Consequences
- Repair loop bounded (`max_repair_loops`), hết quota → BLOCKED có lý do.
- Finding BLOCK = không được commit; WARNING hiển thị nhưng không chặn.
