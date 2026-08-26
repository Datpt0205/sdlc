# Architecture — Local Agentic Coding Control Plane

> Source of truth thiết kế: `PLAN.md` (repo root). File này là bản tóm tắt vận hành
> cho người code (và cho coding agent đọc mỗi session).

## Big picture

```text
UPSTREAM (out of scope): BA / Jira / BMAD / Spec Kit → approved spec
                                   │
                                   ▼
┌───────────────────────────────────────────────────────────────┐
│ apps/web — Telemetry Cockpit (Next.js)                        │
│   Runs | New Run | Run Cockpit (plan/activity/diff/approval)  │
└──────────────────────────────┬────────────────────────────────┘
                               │ HTTP + SSE
┌──────────────────────────────▼────────────────────────────────┐
│ apps/api — FastAPI (inbound adapter)                          │
│   Application use cases + run pipeline (state machine)        │
│   OrchestratorPort ← SimplePlannerOrchestrator (Phase 1)      │
│                    ← DeepAgentsAdapter        (Phase 2)       │
│   CodingAgentPort  ← MockCodingAgentAdapter | ClaudeCodeCli   │
│   GitPort          ← LocalGitAdapter (worktree/commit/push)   │
│   GitHubWritePort  ← GitHubPrWriteAdapter (PR sau approval)   │
│   TestRunnerPort   ← SubprocessTestRunner                     │
│   EventPublisherPort ← SqliteBackedInProcessEventBus          │
└──────────────────────────────┬────────────────────────────────┘
                               ▼
        SQLite (runs, run_events append-only, approvals,
                artifacts, coding_sessions, acceptance_items)
        .local-data/runs/<run-id>/ (spec copy, plan, findings…)
        .local-worktrees/<repo>/<run-id>/ (isolated source)
```

## Bounded contexts (domain/)

| Context | Aggregate / concepts | Ghi chú |
|---|---|---|
| `execution` | `ExecutionRun`, `RunStatus`, `RunPhase`, `ExecutionBudget` | state machine, luật commit-sau-approval |
| `planning` | `ExecutionPlan`, `PlanItem` (acceptance_refs) | không gắn Deep Agents TODO object |
| `workspace` | `Workspace`, `ChangeSet`, `FileChange` | worktree metadata |
| `approval` | `ApprovalRequest`, `ApprovalAction` | COMMIT / PUSH / CREATE_PR / DANGEROUS_COMMAND |

## Run state machine

```text
CREATED → PREFLIGHT → INPUT_VALIDATING → INPUT_READY → CONTEXT_GATHERING
        → PLANNING → PLAN_READY → CODING → VERIFYING → REVIEWING
        → AWAITING_APPROVAL → COMMITTING → COMPLETED

REVIEWING/VERIFYING fail → REPAIRING → CODING (tối đa max_repair_loops)
Bất kỳ đâu → FAILED (lỗi hạ tầng/model) | BLOCKED (cần input, resume được) | CANCELLED
```

Luật cứng (enforce trong domain, có unit test):

- Không vào `COMMITTING` khi approval chưa granted.
- Không `COMPLETED` khi verification chưa pass.
- `BLOCKED` resume được về phase hợp lệ; `FAILED` cần recovery flow.
- Completed run immutable (trừ annotation).

## Event model

Append-only `run_events` (xem `PLAN.md` §16). Envelope:
`event_id, run_id, sequence, timestamp, source, actor_type, actor_id, type, payload`.
UI reconstruct state = initial snapshot + event stream; SSE hỗ trợ `Last-Event-ID`
replay từ DB rồi subscribe live bus (persist-first, publish-second).

## Layering

Xem `dependency-rules.md`. Tóm tắt: domain thuần Python; application chỉ biết ports;
adapters implement ports; infrastructure (composition_root) nối dây tất cả.

## Nơi bắt đầu đọc code

1. `domain/execution/run.py` — aggregate + transitions.
2. `application/ports.py` — mọi ranh giới ra ngoài.
3. `application/use_cases/execute_run.py` — pipeline một run.
4. `adapters/outbound/claude_code/cli_adapter.py` — stream-json normalizer.
5. `adapters/inbound/http/` — API + SSE.
