# Local Agentic Coding Control Plane

Nền tảng agentic coding chạy **local trên máy cá nhân**: đưa vào *repository + approved
spec (+ Figma/GitHub context nếu có)*, hệ thống tự phân tích codebase, lập implementation
plan, giao coding cho Claude Code trong **Git worktree cô lập**, chạy test/review, và
hiển thị toàn bộ execution telemetry realtime trên **Telemetry Cockpit** — dừng ở
**human approval** trước khi commit.

> **Boundary:** platform này KHÔNG làm Business Analysis, không tự tạo spec.
> Spec Kit / BMAD / Jira / BA chỉ là upstream producer. Control Plane bắt đầu khi
> **implementation contract đã sẵn sàng**. Xem [PLAN.md](PLAN.md) để hiểu toàn bộ thiết kế.

```text
Approved Spec + Repo (+ Design)
        →  AI Implementation Run   (isolated git worktree)
        →  Live Execution Cockpit  (SSE, append-only events)
        →  Review / Approval       (human gate)
        →  Working Code            (commit trên branch agent/<run-id>)
```

## Cấu trúc monorepo

```text
apps/api        FastAPI backend — DDD + Clean Architecture + Hexagonal
apps/web        Next.js Telemetry Cockpit (TypeScript + Tailwind + TanStack Query)
contracts/      Implementation input contract + sample approved spec
docs/           Architecture docs + ADR-001..012
skills/         Deep Agent orchestration skills (Phase 2+)
.claude/        Claude Code rules / skills / agents / hooks cho coding executor
fixtures/       Repo + spec mẫu cho golden vertical slice
scripts/        preflight.py, dev scripts
.local-data/    Runtime data per-run (gitignored)
```

## Yêu cầu máy

- Python 3.11+ và **uv**
- Node 20+ và **pnpm**
- Git (hỗ trợ worktree)
- **Claude Code CLI** (`claude`) — chỉ cần khi chạy coding executor thật;
  không có vẫn chạy được vertical slice bằng `CODING_AGENT=mock`.

Kiểm tra một lệnh:

```bash
python scripts/preflight.py
```

## Chạy nhanh nhất — Docker (một lệnh)

```bash
docker compose up --build     # api :8000 + cockpit :3000
./scripts/docker-demo.ps1     # tạo demo repo bên trong container
# mở http://localhost:3000 → New Run, dùng đường dẫn CONTAINER mà script in ra
```

Lưu ý Docker mode:

- Repo muốn cho agent làm việc phải đặt trong `./workspace/` (mount vào
  `/workspace`); trong form New Run dùng đường dẫn container (`/workspace/...`).
- Trong container chỉ chạy được `CODING_AGENT=mock` — Claude Code CLI cần
  đăng nhập trên host. Muốn dùng Claude Code thật → chạy native bên dưới.

## Chạy native (cần cho Claude Code thật)

Backend:

```bash
cd apps/api
uv sync
uv run alembic upgrade head
uv run uvicorn agentic_platform.main:app --reload --port 8000
```

Frontend:

```bash
cd apps/web
pnpm install
pnpm dev        # http://localhost:3000, proxy API → http://localhost:8000
```

Windows PowerShell tiện hơn thì dùng:

```powershell
./scripts/dev-api.ps1
./scripts/dev-web.ps1
```

## Golden vertical slice (Scenario A)

1. Mở cockpit → **New Run**.
2. Repository: `fixtures/demo-python-app` (đường dẫn tuyệt đối), base branch `main`,
   spec: `fixtures/specs/add-health-endpoint.md`.
3. Run tự chạy: preflight → validate/copy/hash spec → tạo worktree →
   plan → coding (Claude Code hoặc mock) → tests → review → **AWAITING_APPROVAL**.
4. Xem diff trong cockpit → **Approve Commit** → commit được tạo trên branch
   `agent/<run-id>` trong worktree cô lập. Repo gốc không bị đụng.

## Quality gates

```bash
cd apps/api
uv run ruff check .
uv run mypy src
uv run pytest

cd apps/web
pnpm lint
pnpm typecheck
pnpm build
```

## Cấu hình

Copy `.env.example` → `apps/api/.env` và chỉnh:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `CODING_AGENT` | `mock` | `claude_cli` để dùng Claude Code thật |
| `CLAUDE_BIN` | `claude` | đường dẫn Claude Code CLI |
| `DATA_DIR` | `.local-data` | nơi lưu run workspace + SQLite |
| `MAX_REPAIR_LOOPS` | `2` | số vòng repair tối đa khi test fail |

## Trạng thái roadmap

- ✅ Phase 0 — Foundation (domain, state machine, persistence, contracts, docs)
- ✅ Phase 1 — Golden vertical slice (worktree, coding adapter, SSE, cockpit, approval, commit)
- ✅ Phase 2 (P8) — Deep Agents orchestrator: `DeepAgentsOrchestratorAdapter`
  (read-only repo tools, structured plan output, auto-fallback SimplePlanner).
  Model KHÔNG khoá Anthropic — OpenAI key dùng được:
  `ORCHESTRATOR=deep_agents`, `ORCHESTRATOR_MODEL=openai:gpt-4.1`,
  `OPENAI_API_KEY=sk-...` trong `apps/api/.env` + `uv sync --extra orchestrator`.
- ✅ Phase 3 — Reviewer framework: ReviewerPort + 4 deterministic reviewers
  (change/acceptance-gate/test/code) + structured findings PASS/WARNING/BLOCK
  + repair-on-review-block bounded + Review findings panel trên cockpit.
  LLM reviewer subagents cắm vào cùng port sau.
- 🟡 Phase 4 — Hooks: PreToolUse dangerous-command guard đã có
  (`.claude/hooks/pre_tool_guard.py`); tool telemetry đã có qua stream-json.
- ✅ Phase 5 (P12–P14) — External context + browser verification:
  - GitHub issue/PR context (`github_context_url`) → artifact + đưa vào coding
    prompt; repo private cần `GITHUB_TOKEN`. Lỗi fetch = warning, không giết run.
  - Figma context agent (`figma_url` + `FIGMA_TOKEN`) → normalized
    `inputs/figma-context.json` (context quarantine).
  - Playwright browser verification: tự chạy `npx playwright test` khi worktree
    có Playwright setup; browser đỏ = verify fail → repair loop.
  - `.mcp.json` whitelist GitHub/Figma MCP cho Claude Code coding sessions.
- ✅ Phase 6 (P15) — OTel → Phoenix (developer observability, ADR-007):
  `OTEL_ENABLED=true` + `uv sync --extra observability` +
  `uvx arize-phoenix serve`; mỗi RunEvent thành span (`agentic.run_id`).
  Phoenix tắt thì platform vẫn chạy.

Chạy coding executor thật: cài Claude Code (`npm i -g @anthropic-ai/claude-code`),
đăng nhập bằng lệnh `claude`, rồi đặt `CODING_AGENT=claude_cli` trong `apps/api/.env`.
