---
name: commit-ready
description: Checklist readiness trước khi xin approval commit — dùng khi kết thúc một run/task, trước khi trình diff cho human duyệt. Skill chỉ kết luận readiness; commit vẫn đi qua approval policy.
---

# commit-ready

## Checklist (trả lời TỪNG dòng, kèm evidence)

```text
[ ] Mọi acceptance criteria trong scope covered? (AC-xx → test/evidence)
[ ] Tests green? (uv run pytest / pnpm test — số liệu thật)
[ ] Architecture gates green? (dependency rules test, ruff, mypy, typecheck)
[ ] Review BLOCK findings = 0? (WARNING liệt kê kèm lý do chấp nhận)
[ ] Còn TODO/FIXME mới bỏ quên trong diff?
[ ] Còn debug code (print, console.log, breakpoint)?
[ ] Có secret/token/key trong diff?
[ ] Có file generated lớn/untracked artifact lọt vào diff?
[ ] Scope deviation so với approved spec? (có → liệt kê, chờ human)
```

## Output

`READY` hoặc `NOT READY + danh sách chặn`. KHÔNG tự commit/push — approval là
của human qua control plane (ADR-008).
