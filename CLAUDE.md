# CLAUDE.md — Local Agentic Coding Control Plane

## Project purpose

Local-first control plane cho agentic coding: nhận **approved spec + repo**, tự
implement trong **git worktree cô lập**, stream telemetry qua SSE, dừng ở human
approval trước commit. KHÔNG làm BA/spec authoring — spec là external input contract.
Đọc `PLAN.md` cho thiết kế đầy đủ.

## Repository map

```text
apps/api/src/agentic_platform/
  domain/          # pure Python — KHÔNG import framework
    execution/     # ExecutionRun aggregate, RunStatus state machine
    planning/      # ExecutionPlan, PlanItem
    workspace/     # Workspace, ChangeSet
    approval/      # ApprovalRequest
  application/     # use cases + ports (Protocol) + DTO
  adapters/
    inbound/http/  # FastAPI routers, SSE
    outbound/      # persistence(SQLite), git, claude_code, mock_coding, testrunner, eventbus
  infrastructure/  # config, db, composition_root
apps/web/          # Next.js cockpit (app router, Tailwind, TanStack Query)
contracts/         # implementation-input.schema.json + examples/sample-spec.md
docs/architecture/ # architecture.md, dependency-rules.md, adr/
fixtures/          # demo-python-app + specs cho vertical slice
```

## Architecture principles (BẮT BUỘC)

- DDD + Clean Architecture + Hexagonal. Dependency direction:
  `domain ← application ← adapters ← infrastructure`.
- **Domain KHÔNG import**: FastAPI, SQLAlchemy, LangChain, deepagents, anthropic,
  MCP SDK, subprocess. Chỉ stdlib.
- Application chỉ import domain; external I/O đi qua ports (`application/ports.py`).
- Adapter dịch external error → application/domain error; không leak SDK object.
- Deterministic rule = code/hook/gate, không phải prompt.
- `run_events` là append-only; không update/delete lịch sử event.
- Chi tiết: `docs/architecture/dependency-rules.md` + `.claude/rules/`.

## Build / test commands

```bash
# backend (từ apps/api)
uv sync
uv run pytest
uv run ruff check .
uv run ruff format .
uv run mypy src
uv run alembic upgrade head
uv run uvicorn agentic_platform.main:app --reload --port 8000

# frontend (từ apps/web)
pnpm install && pnpm dev
pnpm lint && pnpm typecheck && pnpm build
```

## Forbidden

- Domain import framework (xem trên) — gate: test `tests/unit/test_dependency_rules.py`.
- Claude Code edit trực tiếp main working tree khi auto-edit — mọi run dùng worktree.
- Commit/push/create PR bypass approval gate.
- `git push --force`, `git reset --hard` trên user branch, `rm -rf` ngoài workspace.
- Lưu secret/token vào `run_events` hay SQLite.

## Definition of Done

- `uv run pytest` + `ruff check` + `mypy src` xanh (apps/api).
- `pnpm lint` + `pnpm typecheck` + `pnpm build` xanh (apps/web).
- Không vi phạm dependency rules; không TODO/debug code bỏ quên.
- Spec liên quan: mọi acceptance criteria có evidence (test hoặc lý do).

## Key docs

- `PLAN.md` — thiết kế tổng thể (source of truth).
- `docs/architecture/architecture.md`, `docs/architecture/dependency-rules.md`.
- `docs/architecture/adr/` — ADR-001..012.
- `contracts/examples/sample-spec.md` — format spec chuẩn.
