# Deep Agent orchestration skills (Phase 2+)

Skills cho **Deep Agents main orchestrator** — khác với `.claude/skills/`
(dành cho Claude Code coding executor bên trong coding session).

```text
Deep Agent Skill  = orchestration procedure (điều phối run)
Claude Code Skill = coding procedure (bên trong coding session)
```

Phase 1 dùng `SimplePlannerOrchestrator` deterministic nên các skill này chưa
được nạp runtime; chúng là SOP chuẩn bị cho `DeepAgentsAdapter` (ADR-001).

| Skill | Dùng khi |
|---|---|
| `start-feature-run` | Ingest input contract, validate implementation readiness, quyết BLOCK/tiếp |
| `inspect-repository` | Giao codebase-explorer, tổng hợp codebase map vào run workspace |
| `prepare-coding-context` | Chọn context/file/pattern đưa vào coding task, tránh context bloat |
| `recover-failed-run` | Phân loại failure (MODEL_AUTH/TEST_FAILED/…), quyết resume từ checkpoint nào |
| `review-completion` | Điều phối reviewer subagents, gom findings, quyết repair hay xin approval |
