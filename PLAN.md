# PLAN — Local Agentic Coding Control Plane

> **Mục tiêu:** xây một nền tảng agentic coding chạy local trên máy cá nhân, nơi người dùng đưa vào **repository + spec đã được duyệt + Figma design (nếu có) + context liên quan**, sau đó hệ thống tự phân tích codebase, lập implementation plan, điều phối subagent/skill/MCP, giao coding cho Claude Code, chạy test/review và hiển thị toàn bộ execution telemetry mà không cần ngồi điều khiển IDE từng function.
>
> **Boundary quan trọng:** platform này **không làm Business Analysis, không tự tạo PRD/spec, không chạy BMAD/Spec Kit như một phần của core workflow**. Spec Kit, BMAD, Jira, Confluence hoặc BA/Architect chỉ là **upstream producer** có thể tạo ra spec trước đó. Control Plane bắt đầu từ thời điểm **implementation contract đã sẵn sàng**.
>
> **Kiến trúc chủ đạo:** Deep Agents làm **orchestration core / implementation process owner**; Claude Code làm **coding executor**; GitHub/Figma/Playwright cung cấp external context/tool; Git worktree cô lập source; toàn bộ execution được chuẩn hóa thành event để hiển thị trên **Telemetry Cockpit**.
>
> **Phạm vi bản đầu:** local-first, single user, single machine, chưa tối ưu multi-tenant/cloud/HA. Source base bắt buộc tuân theo **DDD + Clean Architecture + Hexagonal Architecture** để có thể thay framework/model/integration mà không rewrite domain.

---

## 1. Kết luận kiến trúc

Có thể build được trên máy local và nên build theo mô hình **Spec → Working Software**, không phải Idea → Spec → Code.

```text
UPSTREAM — OUT OF SCOPE
────────────────────────────────────────────────────────────────────
BA / Product / Architect / Jira / Confluence / BMAD / Spec Kit
                              │
                              │ approved spec + acceptance criteria
                              │ optional Figma URL / GitHub context
                              ▼
════════════════════════════════════════════════════════════════════
            LOCAL AGENTIC CODING CONTROL PLANE
════════════════════════════════════════════════════════════════════

┌──────────────────────────────────────────────────────────────────┐
│                       LOCAL WEB CONTROL PLANE                    │
│                                                                  │
│ Repo + Approved Spec + Figma URL + Additional Context            │
│                                                                  │
│ Plan | Agents | Skills | MCP | Files | Tests | Diff | Approval   │
└───────────────────────────────┬──────────────────────────────────┘
                                │ HTTP + SSE
                                ▼
┌──────────────────────────────────────────────────────────────────┐
│                    APPLICATION / ORCHESTRATOR                    │
│                                                                  │
│ Run lifecycle / gates / event publishing / recovery              │
│                                │                                 │
│                       Deep Agents Core                           │
│                    Implementation Process Owner                  │
│                                │                                 │
│      ┌──────────────┬──────────┼──────────┬──────────────┐       │
│      ▼              ▼          ▼          ▼              ▼       │
│ Codebase         Architecture Figma     Test          Code       │
│ Explorer         Reviewer     Context   Reviewer      Reviewer   │
│ subagent         subagent     agent*    subagent      subagent   │
└───────────┬──────────────────────────────┬───────────────────────┘
            │                              │
            ▼                              ▼
  Claude Code Adapter                MCP / External Context
  coding executor                    GitHub / Figma
            │
            ▼
   isolated Git worktree
            │
            ▼
  edit → verify → review → repair
            │
            ▼
       commit / PR gate
```

`Figma Context Agent` chỉ được dùng khi run có Figma design hoặc UI acceptance criteria yêu cầu design verification.

### Nguyên tắc quan trọng nhất

**Deep Agents không được trở thành domain layer.**

Deep Agents là orchestration harness ở adapter/application boundary. Domain không được import `deepagents`, `langchain`, `langgraph`, `anthropic`, MCP SDK, FastAPI, SQLAlchemy hoặc framework UI.

Điều này đảm bảo:

- có thể đổi Deep Agents sang harness khác mà không phá domain;
- có thể đổi Claude Code sang coding executor khác;
- có thể đổi GitHub/Figma connector mà không đổi application use case;
- business state của một coding run test được không cần LLM;
- deterministic rule vẫn nằm trong code/hook/gate, không bị biến thành prompt;
- DDD + Clean Architecture + Hexagonal Pattern được enforce thật.

### Một câu định vị sản phẩm

> **Give me an approved spec + design + repository; I will implement it autonomously while showing every observable step, gate and artifact.**

---

# 2. Mục tiêu sản phẩm bản local

## 2.1 User story chính

Người dùng mở web local và nhập:

```text
Repository: C:\Projects\dw
Approved Spec: C:\Specs\telemetry-run.md
Figma URL: https://figma.com/design/...   # optional
GitHub Issue/PR URL: ...                   # optional context
Additional Context: ADR/API contract/...   # optional
```

Spec là **source of truth cho scope và acceptance criteria**. UI có thể cho nhập một dòng `Run title / implementation note`, nhưng dòng này **không được thay thế spec**.

Sau đó hệ thống tự thực hiện:

1. preflight repository, Claude Code, Git và integration cần thiết;
2. validate implementation input contract;
3. copy/hash spec vào run workspace để audit;
4. tạo isolated Git worktree;
5. phân tích source base và dependency boundaries;
6. lấy Figma/GitHub context nếu run yêu cầu;
7. lập implementation plan + TODO realtime;
8. gọi specialist subagents khi cần reasoning/context isolation;
9. giao từng implementation task cho Claude Code;
10. stream tool/subagent/file/test/session event lên UI;
11. chạy deterministic quality gates;
12. chạy architecture/test/code review;
13. repair loop có giới hạn nếu review/test fail;
14. dừng ở human approval trước commit/push/create PR;
15. xuất final diff + test evidence + review findings + artifacts.

Nếu spec thiếu dữ liệu cần thiết để code an toàn, hệ thống **BLOCK và yêu cầu human bổ sung input**; không tự biến mình thành BA để invent requirement.

## 2.2 Trải nghiệm mong muốn

Không còn:

```text
open IDE
→ chat Claude
→ bảo sửa function A
→ xem
→ bảo sửa function B
→ chạy test
→ paste lỗi lại
→ tiếp tục
```

Mà chuyển thành:

```text
Approved Spec + Repo + Design
           ↓
   AI Implementation Run
           ↓
 Live Execution Cockpit
           ↓
   Review / Approval
           ↓
      Working Code
```

## 2.3 Input source được phép

Platform không phụ thuộc spec được tạo bằng công cụ nào.

```text
BA viết Markdown/PDF          ┐
Jira / Confluence            │
BMAD artifact                ├──→ Approved Implementation Contract
GitHub Spec Kit artifact     │
Architect handoff            ┘
                                      │
                                      ▼
                              Coding Control Plane
```

POC nên canonicalize về một `spec.md` trong run workspace để implementation agents có format ổn định.

---

# 3. Non-goals của POC

Không làm ở phiên bản đầu:

- idea generation / product discovery;
- requirement elicitation;
- PRD generation;
- tự tạo hoặc tự approve specification;
- chạy BMAD workflow như một dependency của product;
- chạy GitHub Spec Kit workflow như một dependency của product;
- tự quyết business requirement khi spec thiếu;
- solution architecture từ business idea trắng;
- multi-user / multi-tenant;
- Kubernetes / distributed task queue;
- agent chạy 24/7;
- cloud sandbox;
- tự merge vào `main`;
- tự deploy production;
- tự push/create PR nếu chưa có approval policy;
- vector database cho toàn codebase ở POC;
- fine-tuning;
- multi-repository transaction;
- autonomous coding không giới hạn budget/turn;
- full enterprise RBAC.

POC phải ưu tiên **một vertical slice đơn giản nhưng chạy thật:**

```text
approved spec
→ isolated worktree
→ analyze
→ plan
→ Claude Code edit
→ live telemetry
→ tests
→ review
→ approval
→ commit
```

---

# 4. Tech stack đề xuất

## 4.1 Backend / Agent runtime

| Thành phần | Chọn | Vai trò |
|---|---|---|
| Language | **Python 3.12+** | Agent/runtime/backend |
| Package manager | **uv** | env + dependency + lockfile |
| Agent core | **LangChain Deep Agents** | planning, subagents, skills, filesystem, HITL |
| Stateful runtime | **LangGraph primitives qua Deep Agents** | thread/checkpoint/interrupt/stream |
| API | **FastAPI** | local HTTP API |
| Streaming | **SSE** | realtime one-way execution event |
| Validation | **Pydantic v2** | API/event/config schemas |
| ORM | **SQLAlchemy 2.x** | persistence adapter |
| Migration | **Alembic** | schema evolution |
| Local DB | **SQLite + WAL** | run metadata/event/approval |
| Observability | **OpenTelemetry** | common trace standard |
| LLM observability UI | **Arize Phoenix local** | traces/evals/debugging |
| Tests | **pytest** | backend tests |
| Lint/format | **Ruff** | fast deterministic checks |
| Type check | **Pyright** hoặc mypy | static typing gate |

### Vì sao SQLite ở POC

Máy local single-user không cần Postgres ngay.

SQLite giúp:

- không bắt Docker phải chạy;
- startup một command;
- dễ backup/reset;
- đủ cho run metadata + append-only events;
- architecture vẫn dùng repository port nên đổi sang Postgres sau không ảnh hưởng domain.

**Không được viết domain phụ thuộc SQLite.**

---

## 4.2 Frontend

| Thành phần | Chọn | Vai trò |
|---|---|---|
| Framework | **Next.js App Router – current stable** | local control plane |
| Language | **TypeScript strict** | frontend |
| UI | **Tailwind CSS + shadcn/ui** | nhanh, dễ customize |
| Server state | **TanStack Query** | fetch/cache API |
| Live events | Native **EventSource/SSE** | execution stream |
| Forms | React Hook Form + Zod | run creation/config |
| Icons | Lucide | UI |
| Diff | lightweight diff viewer | code changes |
| Markdown | react-markdown | spec/result/artifact preview |

### Không dùng Redux ở POC

Execution state là server-owned state. UI chỉ cần:

- TanStack Query cho snapshots;
- event reducer cho SSE events;
- local component state.

---

## 4.3 AI models

### Default orchestrator model

**Claude Sonnet 5**.

Dùng cho Deep Agents main orchestrator vì hiện là model mạnh cho coding/tool/agentic workload và đủ hợp lý hơn Opus cho vòng điều phối thường xuyên.

```text
ORCHESTRATOR_MODEL=claude-sonnet-5
```

### Optional high-reasoning reviewer

**Claude Opus 5** chỉ dùng cho:

- architecture review khó;
- migration lớn;
- security-critical review;
- conflict giữa spec và codebase.

Không dùng Opus cho mọi step vì lãng phí.

### Cảnh báo authentication

Claude subscription / Claude Code subscription **không đồng nghĩa tự động có Claude API key cho Deep Agents**.

Do đó cấu hình provider phải tách:

```text
Coding executor:
    Claude Code local authentication

Deep Agent orchestrator:
    model provider API credential
```

Nếu chưa muốn dùng Anthropic API, tạo `ModelProviderPort` để hỗ trợ:

```text
anthropic
openrouter
ollama
```

Nhưng POC đáng tin cậy nhất vẫn nên dùng model API tốt cho orchestrator.

Local Ollama chỉ là fallback/dev smoke test, không nên lấy một model nhỏ làm benchmark chất lượng của toàn platform.

---

# 5. Claude Code: chọn cách tích hợp

## 5.1 Phase 1 — Claude Code CLI adapter

Dùng Claude Code CLI non-interactive:

```bash
claude -p "<task>" \
  --output-format stream-json \
  --verbose \
  --include-partial-messages \
  --include-hook-events \
  --forward-subagent-text
```

Ưu điểm:

- tận dụng Claude Code đã cài;
- cùng skills/hooks/MCP của Claude Code;
- stream được JSON realtime;
- nhìn được tool calls;
- nhìn được subagent tree;
- nhìn được hook lifecycle;
- cuối run có usage/session metadata;
- không phải tự parse terminal text.

### Adapter interface

```python
class CodingAgentPort(Protocol):
    async def execute(
        self,
        request: CodingExecutionRequest,
    ) -> AsyncIterator[CodingAgentEvent]: ...
```

Implementation:

```text
ClaudeCodeCliAdapter
```

Domain/application không biết command `claude` là gì.

## 5.2 Phase 2 — Claude Agent SDK adapter

Sau khi vertical slice ổn, có thể thêm:

```text
ClaudeAgentSdkAdapter
```

Lợi ích:

- native message objects;
- permission callbacks;
- interrupts;
- structured output;
- session control tốt hơn;
- custom tools dễ hơn;
- ít phụ thuộc subprocess parsing.

Nhưng không cần bắt đầu bằng SDK nếu mục tiêu đầu tiên là chứng minh local end-to-end.

---

# 6. Deep Agents dùng làm gì trong platform

Deep Agents là **implementation supervisor**, không phải BA và không phải coding engine duy nhất.

## 6.1 Main Deep Agent — Implementation Process Owner

Main agent chịu trách nhiệm:

- ingest approved spec và acceptance criteria;
- kiểm tra input có đủ để bắt đầu implementation không;
- lập TODO/implementation plan;
- quản lý filesystem workspace của run;
- chọn skill;
- chọn subagent;
- request context từ tools/MCP;
- quyết định task nào giao cho Claude Code;
- tổng hợp structured findings;
- điều phối test/review/repair loop;
- dừng tại human approval gate;
- resume từ persisted state khi có failure.

Main agent **không được**:

- invent business requirements;
- rewrite approved scope nếu không có human decision;
- trực tiếp push/merge bypass gate;
- biến deterministic quality rule thành subjective LLM check.

## 6.2 Deep Agents capabilities sẽ tận dụng

### Planning / TODO

Map trực tiếp ra UI:

```text
✓ Validate implementation input
✓ Inspect repository
✓ Load Figma context
✓ Build implementation plan
● Implement application use case
○ Implement adapter/API
○ Implement UI
○ Run deterministic gates
○ Architecture review
○ Test review
○ Code review
○ Request approval
```

### Filesystem

Mỗi run có workspace riêng:

```text
.local-data/
  runs/
    <run-id>/
      inputs/
        spec.md
        spec.sha256
        figma-context.json
      context/
        codebase-map.md
        architecture-findings.md
      plan/
        implementation-plan.md
      findings/
        tests.json
        review.json
      artifacts/
      logs/
      snapshots/
```

Filesystem dùng để offload context và lưu working artifacts; source of truth runtime vẫn là repo/worktree + DB + external systems tương ứng.

### Subagents

Dùng cho reasoning chuyên biệt hoặc context quarantine. Không tạo subagent chỉ để gọi một deterministic command.

### Skills

Load procedure đúng lúc, tránh system prompt khổng lồ. Tách rõ:

```text
Deep Agent Skill  = orchestration procedure
Claude Code Skill = coding procedure inside coding session
```

### HITL

Interrupt ở các action:

- commit nếu policy yêu cầu;
- push;
- create PR;
- destructive migration;
- delete file số lượng lớn;
- dependency major upgrade;
- command nguy hiểm;
- scope deviation so với approved spec.

### Streaming

Map Deep Agent stream thành `RunEvent` rồi gửi SSE. UI không hiển thị private chain-of-thought; chỉ hiển thị observable activity/status/tool/artifact/finding.

### Permissions

Deep Agent và subagent chỉ được đọc/ghi path/tool đúng nhiệm vụ. Review agent mặc định read-only đối với source.

### Memory

Không cần long-term memory trong POC. Nếu thêm sau, chỉ dùng cho stable preference/learned instruction; không lưu branch status, test state hoặc GitHub state vào memory.

---

# 7. Subagent design

Không tạo agent theo tên hệ thống (`GitAgent`, `TestAgent`) nếu nhiệm vụ thực chất chỉ là chạy tool. Subagent phải có **reasoning responsibility rõ ràng** và trả structured result về Main Agent.

## 7.1 POC subagents

### `codebase-explorer`

Mục tiêu: giảm context bloat cho Main Agent và xác định nơi cần sửa trước khi coding.

Input:

```text
approved spec
repository/worktree
architecture docs
```

Nhiệm vụ:

- tìm bounded context/module liên quan;
- tìm entity/use case/port/adapter/component/test liên quan;
- nhận diện pattern hiện có để tái sử dụng;
- chỉ ra file có khả năng bị ảnh hưởng;
- không sửa code.

Structured output:

```json
{
  "bounded_contexts": ["execution", "observability"],
  "affected_modules": [],
  "relevant_files": [],
  "existing_patterns": [],
  "risks": []
}
```

### `architecture-reviewer`

Chạy **trước coding** để review plan và **sau coding** để review diff khi cần.

Check:

- DDD bounded context placement;
- dependency direction;
- ports/adapters boundary;
- business logic có lọt vào controller/ORM/React component không;
- domain có import framework không;
- change có tạo coupling không cần thiết không.

Output luôn theo:

```text
PASS | WARNING | BLOCK
reason
evidence
recommended_action
```

Reviewer mặc định read-only.

### `figma-context-agent`

Chỉ spawn khi có `figma_url` hoặc implementation scope có UI yêu cầu bám design.

Nhiệm vụ:

- gọi Figma MCP;
- lấy component/variable/layout/state/asset context cần thiết;
- map design component sang component đang tồn tại trong repo;
- ghi context cô đọng ra workspace;
- không code UI trực tiếp.

Mục tiêu chính là **context quarantine**: Main Agent không phải giữ toàn bộ Figma tree.

### `test-reviewer`

Không dùng để chạy `pytest`/`pnpm test`; việc chạy test là deterministic tool.

Nó review:

- acceptance criteria nào đã/ chưa có test;
- unit/integration/e2e coverage có đúng boundary không;
- test có chỉ test implementation detail không;
- regression risk còn lại;
- failure nào là code bug vs environment/integration issue.

### `code-reviewer`

Chạy trên final diff hoặc repair iteration:

- spec compliance;
- correctness;
- error handling;
- security basics;
- naming/readability;
- dead/debug code;
- risky generated change;
- missing test.

Không tự sửa code trừ khi Main Agent tạo một explicit repair task rồi giao lại cho Coding Executor.

## 7.2 Structured finding contract

Tất cả reviewer subagents trả format chung:

```json
{
  "status": "pass|warning|block",
  "summary": "...",
  "findings": [
    {
      "severity": "low|medium|high|critical",
      "title": "...",
      "evidence": ["path:line or artifact"],
      "recommended_action": "..."
    }
  ]
}
```

Main Agent quyết định flow tiếp theo; subagent không sở hữu lifecycle của run.

## 7.3 Phase sau

Chỉ thêm khi có evidence cần chuyên môn riêng:

```text
security-reviewer
migration-reviewer
performance-reviewer
accessibility-reviewer
```

Không thêm agent chỉ để dashboard trông "multi-agent".

---

# 8. Phân biệt Tool, Skill, Subagent, MCP

Đây phải là rule trong source design.

```text
Tool      = hành động deterministic / API function
Skill     = procedure / cách làm
Subagent  = specialist reasoning worker
MCP       = chuẩn kết nối external context/tool
```

Ví dụ:

```text
"git diff"                 → Tool
"implement feature safely" → Skill
"review architecture"      → Subagent
"read Figma component"     → MCP
```

Không tạo `GitAgent` chỉ để chạy `git status`.

Không tạo `TestAgent` chỉ để chạy `pytest`.

Hai việc đó là tool/command deterministic.

---

# 9. Claude Code Skills strategy

## 9.1 Không copy một đống community skill ngay từ đầu

Skill chỉ tồn tại khi nó encode một coding SOP lặp lại và có acceptance rõ ràng. POC dùng project-owned skills để kiểm soát hành vi.

```text
.claude/
  skills/
    architecture-guard/
      SKILL.md
    implement-task/
      SKILL.md
    verify-change/
      SKILL.md
    frontend-from-figma/
      SKILL.md
    safe-refactor/
      SKILL.md
    commit-ready/
      SKILL.md
```

## 9.2 Skill 1 — `architecture-guard`

Mục tiêu:

- enforce Clean Architecture;
- DDD bounded contexts;
- dependency rule;
- ports/adapters boundary;
- không import infra vào domain;
- không đặt framework object trong entity/value object.

Skill đọc:

```text
docs/architecture/architecture.md
docs/architecture/dependency-rules.md
docs/architecture/adr/*.md
```

## 9.3 Skill 2 — `implement-task`

Skill **không viết spec**. Nó nhận một implementation task đã trace về acceptance criteria.

Workflow:

1. read task + relevant acceptance criteria;
2. read affected files / existing pattern;
3. map layer/bounded context;
4. implement smallest coherent change;
5. add/update tests;
6. run targeted fast checks;
7. report files changed + unresolved issues;
8. do not silently broaden scope.

## 9.4 Skill 3 — `verify-change`

Workflow:

```text
format
→ lint
→ type check
→ targeted unit tests
→ relevant integration tests
→ frontend test/build if touched
→ acceptance coverage check
```

Deterministic commands are executed by tools/hooks; skill defines sequence and interpretation.

## 9.5 Skill 4 — `frontend-from-figma`

Activate khi có Figma context.

Procedure:

1. consume normalized Figma context từ MCP/artifact;
2. identify design tokens;
3. reuse existing components first;
4. map design component → code component;
5. implement responsive/interaction states;
6. verify UI bằng browser/screenshot test;
7. report intentional visual deviations.

## 9.6 Skill 5 — `safe-refactor`

Enforce:

- behavior-preserving first;
- characterization test trước risky refactor;
- không mix unrelated refactor + feature;
- preserve public contract;
- migration note nếu breaking change.

## 9.7 Skill 6 — `commit-ready`

Checklist trước approval:

```text
acceptance criteria covered?
tests green?
architecture gates green?
review BLOCK findings = 0?
new TODO left?
debug code?
secret?
large generated file?
untracked artifact?
scope deviation?
```

Skill chỉ kết luận readiness; commit/push vẫn qua application approval policy.

---

# 10. CLAUDE.md và Rules

## 10.1 Root `CLAUDE.md`

Chỉ chứa thông tin luôn đúng và cần mọi coding session biết:

- project purpose;
- repository map;
- architecture principles;
- build/test commands;
- forbidden dependency directions;
- Definition of Done;
- path tới spec/current architecture docs.

Không nhét procedure dài vào CLAUDE.md; procedure chuyển thành skill.

## 10.2 `.claude/rules/`

Ví dụ:

```text
.claude/rules/
  python.md
  frontend.md
  domain.md
  adapters.md
  tests.md
```

Rule được scope theo file/path nếu Claude Code hỗ trợ cấu hình tương ứng.

### `domain.md`

```text
- Domain must not import FastAPI, SQLAlchemy, LangChain, Deep Agents, Anthropic.
- Entities contain business invariants only.
- External I/O goes through ports.
- Domain errors are framework-independent.
```

### `adapters.md`

```text
- Adapter implements application port.
- Translate external errors to application/domain errors.
- Never expose SDK response object beyond adapter boundary.
```

---

# 11. Input Contract và boundary với Spec Kit / BMAD

## 11.1 Quyết định

**Không tích hợp GitHub Spec Kit hoặc BMAD vào core POC.**

Lý do:

- responsibility của platform là implementation, không phải product discovery/spec authoring;
- tránh duplicate vai trò với BA/Product/Architect;
- tránh biến POC coding telemetry thành full SDLC platform;
- giảm số framework phải debug cùng lúc;
- một spec tốt phải dùng được bất kể nó sinh ra từ tool nào.

Spec Kit/BMAD vẫn có thể tồn tại **upstream**:

```text
Spec Kit ─┐
BMAD     ─┼──→ approved spec ──→ Coding Control Plane
Jira     ─┤
BA/SA    ─┘
```

Control Plane không chạy command của Spec Kit/BMAD, không giữ state machine của chúng, không bắt target repo phải cài chúng.

## 11.2 Canonical Implementation Input

POC ưu tiên một input contract đơn giản và chạy được thật.

Required:

```yaml
repository_path: C:/Projects/dw
base_branch: develop
spec_path: C:/Specs/feature-x.md
```

Optional:

```yaml
figma_url: https://figma.com/design/...
github_context_url: https://github.com/org/repo/issues/123
additional_context_paths:
  - C:/Specs/api-contract.yaml
  - C:/Specs/adr-012.md
run_title: Implement feature X
```

## 11.3 Canonical spec format cho POC

Không cần invent DSL. Dùng Markdown để Claude Code/Deep Agent đọc trực tiếp.

Minimum sections:

```markdown
# Feature

## Goal

## In Scope

## Out of Scope

## Acceptance Criteria
- AC-01 ...
- AC-02 ...

## API / Data Contract
(optional)

## Design
Figma: ...
(optional)

## Constraints
(optional)
```

Nếu input đến từ PDF/Jira/Confluence/BMAD/Spec Kit, adapter/converter sau này chỉ cần normalize thành artifact Markdown này.

## 11.4 Input readiness gate

Main Agent được phép kiểm tra **implementation readiness**, không được tự làm BA.

BLOCK nếu:

- không có spec;
- không có acceptance criteria nào;
- repo/base branch không tồn tại;
- UI feature bắt buộc Figma nhưng Figma context không truy cập được;
- spec tự mâu thuẫn ở điểm ảnh hưởng implementation;
- required API/data contract được nhắc tới nhưng không cung cấp.

Khi BLOCK:

```text
run.blocked
reason=input_not_implementation_ready
missing=[...]
```

User bổ sung artifact rồi resume run. Không tự invent value để vượt gate.

## 11.5 Traceability

Mỗi implementation task phải có `acceptance_refs`:

```json
{
  "task_id": "T-03",
  "title": "Implement SSE event endpoint",
  "acceptance_refs": ["AC-02", "AC-04"]
}
```

Telemetry UI có thể show:

```text
AC-01 ✓ implemented ✓ tested
AC-02 ✓ implemented ✓ tested
AC-03 ✓ implemented ! review warning
```

Đây là spec compliance cần cho coding platform; không cần mang cả Spec Kit/BMAD lifecycle vào.

---

# 12. MCP plan

## 12.1 GitHub MCP — REQUIRED khi cần GitHub context/action

Dùng **GitHub official MCP Server**.

POC permission policy:

```text
Read repository       ALLOW
Read issue/PR         ALLOW
Search code           ALLOW
Create issue          ASK
Create PR             ASK
Comment PR             ASK
Merge                  DENY
Delete branch          DENY
```

### Không nhầm GitHub MCP với local Git

Local source edit dùng:

```text
git CLI + local worktree
```

GitHub MCP dùng cho:

```text
remote issue
remote PR
remote repository metadata
GitHub actions context
```

## 12.2 Figma MCP — CONDITIONAL

Dùng **official Figma plugin/MCP**.

Claude Code hiện có thể cài plugin Figma chính thức và plugin bao gồm cả MCP config + Figma Agent Skills.

POC:

- read design context;
- components;
- variables;
- layout;
- selected frame;
- optional Code Connect.

Không bật write-to-Figma tự động trong phase đầu.

## 12.3 Playwright — dùng CLI/Skills trước, MCP optional

Microsoft hiện khuyến nghị coding-agent workload cân nhắc **CLI + Skills** do token-efficient hơn MCP cho browser automation thông thường.

Do đó:

```text
Default frontend verification:
    Playwright test/CLI + skill

Optional exploratory browser agent:
    Playwright MCP
```

Điều này giảm tool schema/context bloat.

## 12.4 MCP không nên add chỉ vì "có vẻ hay"

POC MCP whitelist:

```text
1. GitHub
2. Figma
3. Playwright optional
```

Không thêm 15 MCP server ở đầu dự án.

---

# 13. Deep Agent Skills vs Claude Code Skills

Tách 2 nhóm.

## 13.1 Deep Agent skills

Dành cho **orchestration process**:

```text
skills/orchestrator/
  start-feature-run/
  inspect-repository/
  prepare-coding-context/
  recover-failed-run/
  review-completion/
```

## 13.2 Claude Code skills

Dành cho **software engineering execution**:

```text
.claude/skills/
  architecture-guard/
  implement-task/
  verify-change/
  frontend-from-figma/
  safe-refactor/
  commit-ready/
```

Không share bừa cùng một SKILL.md cho hai harness nếu responsibility khác nhau.

---

# 14. Hooks plan cho Claude Code

Hooks là nơi enforce rule deterministic.

## 14.1 `SessionStart`

Action:

- emit telemetry session-start;
- verify current directory là expected worktree;
- report git branch;
- report repo dirty state;
- report loaded config.

## 14.2 `PreToolUse`

Dùng để block dangerous action.

Ví dụ:

- `git push --force` → deny;
- `git reset --hard` → deny hoặc approval;
- write ngoài worktree → deny;
- access `.env` secret → deny nếu không cần;
- `rm -rf` → deny;
- package install global → deny.

## 14.3 `PostToolUse`

Emit telemetry:

```text
tool name
status
duration
affected path
command exit code
```

Không chạy full test suite sau mỗi tool call.

## 14.4 `FileChanged`

Publish:

```text
file.changed
path
operation
```

Có thể chạy format nhanh cho file touched.

## 14.5 `TaskCreated` / `TaskCompleted`

Map Claude internal task vào telemetry task timeline.

## 14.6 `SubagentStart` / `SubagentStop`

Map thành agent tree trên UI.

## 14.7 `Stop` / `SessionEnd`

- save summary;
- collect usage;
- final git diff snapshot;
- publish completion event.

---

# 15. Telemetry architecture

Có **hai lớp telemetry**, không trộn mục tiêu.

## 15.1 Product telemetry / Execution Cockpit

Đây là UI người dùng nhìn thấy.

Nguồn event:

```text
Deep Agents stream
Claude Code stream-json
Claude Code hooks
Git adapter
Test runner
MCP adapter
Approval service
```

Tất cả normalize thành một schema chung.

## 15.2 Developer observability

Dùng:

```text
OpenTelemetry
    ↓
Phoenix local
```

Dùng để debug:

- trace/span;
- LLM latency;
- tool latency;
- token usage;
- failed calls;
- retrieval/tool sequence;
- model comparisons.

Không dùng Phoenix làm user-facing execution cockpit.

---

# 16. Event model

## 16.1 Event envelope

```json
{
  "event_id": "uuid",
  "run_id": "uuid",
  "sequence": 42,
  "timestamp": "UTC ISO-8601",
  "source": "deep_agent|claude_code|hook|git|test|mcp|system",
  "actor_type": "main_agent|subagent|coding_agent|tool|human",
  "actor_id": "architecture-reviewer",
  "type": "tool.completed",
  "trace_id": "...",
  "span_id": "...",
  "payload": {}
}
```

## 16.2 Event types phase 1

```text
run.created
run.started
run.phase_changed
run.completed
run.failed

plan.created
plan.updated
plan.item_started
plan.item_completed

subagent.started
subagent.completed
subagent.failed

skill.loaded
skill.completed

tool.started
tool.completed
tool.failed

mcp.connected
mcp.tool_started
mcp.tool_completed
mcp.tool_failed

artifact.created
artifact.updated
filesystem.changed

coding.session_started
coding.message
coding.tool_started
coding.tool_completed
coding.subagent_started
coding.subagent_completed
coding.retry
coding.usage
coding.session_completed

git.worktree_created
git.diff_updated
git.commit_requested
git.commit_completed

test.started
test.completed
test.failed

approval.requested
approval.approved
approval.rejected

error.raised
```

## 16.3 Append-only

`run_events` là append-only.

UI reconstruct state bằng:

```text
initial run snapshot + event stream
```

Không update/delete history event.

---

# 17. UI — Telemetry Cockpit

## 17.1 Screen 1 — Runs

```text
┌──────────────────────────────────────────────────────────┐
│ Agentic Coding Runs                                      │
│                                                          │
│ [+ New Run]                                              │
│                                                          │
│ Run        Repo        Status       Started     Model     │
│ #104       DW01        Coding       19:02       Sonnet    │
│ #103       Web         Completed    18:10       Sonnet    │
└──────────────────────────────────────────────────────────┘
```

## 17.2 Screen 2 — New Run

Required fields:

```text
Repository path
Base branch
Approved spec path
```

Optional:

```text
Run title / implementation note
Figma URL
GitHub Issue/PR URL
Additional context files
Model profile
Execution budget
Auto-fix retries
```

Checkbox:

```text
[x] create isolated worktree
[x] require approval before commit
[x] run tests
[ ] allow GitHub write actions
```

Không có button "Generate Spec" trong POC.

## 17.3 Screen 3 — Run Cockpit

```text
┌────────────────────────────────────────────────────────────────────────┐
│ RUN #104  Implement Agent Telemetry                   [Cancel] [Pause] │
│ Branch: agent/run-104   Model: Sonnet   Duration: ...                  │
├───────────────────┬────────────────────────────┬───────────────────────┤
│ PLAN              │ AGENT ACTIVITY             │ CONTEXT               │
│                   │                            │                       │
│ ✓ input ready     │ Main Agent                 │ Skills                │
│ ✓ inspect repo    │  ├ Codebase Explorer ✓    │ ✓ architecture-guard  │
│ ✓ Figma context   │  ├ Architect ✓            │ ✓ implement-task      │
│ ● implement       │  └ Claude Code running    │                       │
│ ○ tests           │      Read(...)            │ MCP                   │
│ ○ review          │      Edit(...)            │ ✓ GitHub              │
│ ○ approval        │      Bash(pytest...)       │ ✓ Figma               │
│                   │                            │                       │
├───────────────────┴────────────────────────────┴───────────────────────┤
│ ACCEPTANCE                                                             │
│ AC-01 ✓ implemented ✓ tested                                          │
│ AC-02 ✓ implemented ● verifying                                       │
├────────────────────────────────────────────────────────────────────────┤
│ CHANGES                                                                │
│ M apps/web/.../run-page.tsx                                            │
│ A apps/api/.../event_stream.py                                         │
├────────────────────────────────────────────────────────────────────────┤
│ TESTS                                                                  │
│ ✓ unit 48/48    ✓ typecheck    ● e2e                                  │
├────────────────────────────────────────────────────────────────────────┤
│ APPROVAL                                                               │
│ Ready to commit 12 files                                               │
│ [Review Diff]                 [Approve Commit] [Reject + Feedback]     │
└────────────────────────────────────────────────────────────────────────┘
```

## 17.4 Important UX rule

Không show raw/private chain-of-thought.

Chỉ show observable execution metadata:

- TODO / plan state;
- current actor/subagent;
- tool/MCP call metadata;
- file changes;
- structured findings;
- acceptance traceability;
- test/build status;
- model/tool usage;
- user-visible summary.

Progress bar phải derive từ event/state thật, không chạy timer giả.

---

# 18. Local persistence

## 18.1 SQLite tables

### `runs`

```text
id
repository_path
base_branch
worktree_path
spec_artifact_path
spec_sha256
figma_url
github_context_url
run_title
status
phase
model_profile
created_at
started_at
completed_at
error_code
```

### `run_events`

```text
id
run_id
sequence
timestamp
type
source
actor_type
actor_id
payload_json
trace_id
span_id
```

### `approvals`

```text
id
run_id
action_type
request_payload
status
requested_at
resolved_at
resolution_feedback
```

### `artifacts`

```text
id
run_id
kind
relative_path
mime_type
sha256
created_at
```

### `coding_sessions`

```text
id
run_id
provider
external_session_id
model
started_at
completed_at
usage_json
```

### `acceptance_items`

```text
id
run_id
acceptance_ref
text
implementation_status
test_status
review_status
evidence_json
```

## 18.2 Filesystem artifacts

Không nhét file lớn vào SQLite.

```text
.local-data/
  runs/
    <run-id>/
      inputs/
        spec.md
        spec.sha256
      context/
      plan/
      findings/
      artifacts/
      logs/
      diff/
      snapshots/
```

DB chỉ lưu metadata + path + hash. Original input không bị sửa; run dùng copy/hash để audit/replay.

---

# 19. Git isolation

Mỗi run phải chạy trong worktree riêng.

Ví dụ:

```text
repo:
C:\Projects\dw

run:
.local-worktrees\dw\<run-id>

branch:
agent/<run-id>-telemetry-ui
```

Flow:

```text
git status
↓
validate source branch
↓
git worktree add ... -b agent/<run>
↓
Claude Code cwd = worktree
↓
changes isolated
↓
review diff
↓
approval
↓
commit
↓
optional push/PR
```

### Rule

Claude Code **không được chạy trực tiếp trong main working tree** khi auto-edit mode được bật.

---

# 20. DDD bounded contexts

Platform có thể chia thành các bounded context sau.

## 20.1 `Execution`

Core business concept của một agentic coding run.

Aggregate:

```text
ExecutionRun
```

Value objects:

```text
RunId
RunStatus
RunPhase
RepositoryLocation
ExecutionBudget
```

Rules:

- run phải có repository;
- run không commit khi verify chưa pass;
- approval chưa granted thì state không được sang `COMMITTING`;
- completed run immutable trừ annotation.

## 20.2 `Planning`

Concept:

```text
ExecutionPlan
PlanItem
```

Không gắn chặt với Deep Agents TODO object.

Deep Agent TODO được adapter map sang domain/application plan event.

## 20.3 `CodeWorkspace`

Concept:

```text
Workspace
Branch
ChangeSet
Artifact
```

## 20.4 `Approval`

Aggregate:

```text
ApprovalRequest
```

Action types:

```text
COMMIT
PUSH
CREATE_PR
DANGEROUS_COMMAND
BREAKING_MIGRATION
```

## 20.5 `Integration`

Không cần domain-heavy; chủ yếu application configuration:

```text
GitHubIntegration
FigmaIntegration
McpServerProfile
```

## 20.6 `Observability`

Execution event là application/domain-facing concept.

OpenTelemetry span là infrastructure concept.

Không cho `Span` object chui vào domain.

---

# 21. Clean Architecture / Hexagonal structure

Đề xuất monorepo:

```text
agentic-control-plane/
│
├── apps/
│   ├── api/
│   │   ├── src/
│   │   │   └── agentic_platform/
│   │   │       ├── domain/
│   │   │       │   ├── execution/
│   │   │       │   ├── planning/
│   │   │       │   ├── workspace/
│   │   │       │   └── approval/
│   │   │       │
│   │   │       ├── application/
│   │   │       │   ├── commands/
│   │   │       │   ├── queries/
│   │   │       │   ├── use_cases/
│   │   │       │   ├── ports/
│   │   │       │   └── dto/
│   │   │       │
│   │   │       ├── adapters/
│   │   │       │   ├── inbound/
│   │   │       │   │   └── http/
│   │   │       │   └── outbound/
│   │   │       │       ├── deepagents/
│   │   │       │       ├── claude_code/
│   │   │       │       ├── git/
│   │   │       │       ├── mcp/
│   │   │       │       ├── persistence/
│   │   │       │       ├── filesystem/
│   │   │       │       ├── tests_runner/
│   │   │       │       └── telemetry/
│   │   │       │
│   │   │       ├── infrastructure/
│   │   │       │   ├── config/
│   │   │       │   ├── db/
│   │   │       │   ├── logging/
│   │   │       │   └── composition_root.py
│   │   │       │
│   │   │       └── main.py
│   │   │
│   │   ├── tests/
│   │   │   ├── unit/
│   │   │   ├── contract/
│   │   │   ├── integration/
│   │   │   └── e2e/
│   │   └── pyproject.toml
│   │
│   └── web/
│       ├── app/
│       ├── components/
│       ├── features/
│       │   ├── runs/
│       │   ├── telemetry/
│       │   ├── approvals/
│       │   └── integrations/
│       └── lib/
│
├── skills/
│   └── orchestrator/              # Deep Agent skills
│
├── .claude/
│   ├── skills/                    # Claude Code skills
│   ├── agents/                    # optional coding-session subagents
│   ├── rules/
│   ├── hooks/
│   └── settings.json
│
├── contracts/
│   ├── implementation-input.schema.json
│   └── examples/
│       └── sample-spec.md
│
├── docs/
│   ├── architecture/
│   │   ├── architecture.md
│   │   ├── dependency-rules.md
│   │   └── adr/
│   └── implementation/
│
├── scripts/
├── .local-data/                   # gitignored runtime data
├── .env.example
├── CLAUDE.md
├── Makefile
├── README.md
└── PLAN.md
```

Không có `.specify/` hoặc BMAD runtime folder bắt buộc. Nếu team upstream dùng các tool đó thì artifact được handoff qua input contract.

---

# 22. Dependency rule

Allowed:

```text
Domain
  ↑
Application
  ↑
Adapters
  ↑
Infrastructure / Framework composition
```

Chi tiết:

```text
Domain
    imports: stdlib only / tiny domain helpers

Application
    imports: Domain

Outbound Adapter
    imports: Application ports + Domain

Inbound Adapter
    imports: Application use cases + DTO mapping

Infrastructure
    wires everything
```

Forbidden:

```text
Domain → FastAPI
Domain → SQLAlchemy
Domain → LangChain
Domain → Deep Agents
Domain → Claude SDK
Application → concrete SQLite repository
Application → subprocess
```

---

# 23. Application Ports

Các port tối thiểu:

```python
class RunRepository(Protocol): ...
class EventRepository(Protocol): ...
class ApprovalRepository(Protocol): ...
class WorkspacePort(Protocol): ...
class GitPort(Protocol): ...
class CodingAgentPort(Protocol): ...
class OrchestratorPort(Protocol): ...
class McpToolProviderPort(Protocol): ...
class TestRunnerPort(Protocol): ...
class EventPublisherPort(Protocol): ...
class ClockPort(Protocol): ...
```

Mục tiêu là test use case bằng fake ports.

---

# 24. Run state machine

```text
CREATED
  ↓
PREFLIGHT
  ↓
INPUT_VALIDATING
  ↓
INPUT_READY
  ↓
CONTEXT_GATHERING
  ↓
PLANNING
  ↓
PLAN_READY
  ↓
CODING
  ↓
VERIFYING
  ↓
REVIEWING
  ↓
AWAITING_APPROVAL
  ↓
COMMITTING
  ↓
COMPLETED
```

Failure/stop states:

```text
FAILED
CANCELLED
BLOCKED
```

`BLOCKED` khác `FAILED`:

```text
BLOCKED = cần human/input bổ sung, có thể resume
FAILED  = execution/infrastructure/model/tool thất bại
```

Recovery:

```text
FAILED/BLOCKED
  ↓ resolve cause
persisted safe checkpoint
  ↓
resume legal phase
```

Không resume bằng cách bảo LLM "nhớ xem lúc nãy làm tới đâu". Resume dựa trên persisted run state + event log + artifacts + worktree.

---

# 25. Main end-to-end sequence

```text
User
 │
 │ POST /runs(repo, spec, optional figma/github)
 ▼
CreateRunUseCase
 │
 ├── validate required paths
 ├── copy/hash approved spec
 ├── persist run
 ├── create isolated worktree
 └── emit run.created
 │
 ▼
DeepAgentOrchestrator
 │
 ├── validate implementation readiness
 ├── read architecture rules / CLAUDE.md
 ├── task(codebase-explorer)
 ├── optionally task(figma-context-agent)
 ├── optionally call GitHub/Figma MCP
 ├── create implementation TODO/plan
 ├── task(architecture-reviewer on plan)
 └── map tasks → acceptance criteria
 │
 ▼
CodingAgentPort
 │
 └── ClaudeCodeCliAdapter
       │
       ├── claude -p --output-format stream-json
       ├── project Claude skills
       ├── optional MCP GitHub/Figma
       ├── edit code in worktree
       ├── targeted tests
       └── stream JSON / hook / subagent events
 │
 ▼
Normalize events
 │
 ├── append SQLite event
 ├── publish SSE
 └── emit OTel span/event
 │
 ▼
Deterministic Verification
 │
 ├── format/lint/typecheck
 ├── unit/integration/e2e relevant subset
 └── build if required
 │
 ▼
Reviewer Subagents
 │
 ├── test-reviewer
 ├── architecture-reviewer(diff)
 └── code-reviewer
 │
 ├── BLOCK finding? ── yes ──→ bounded repair task → Claude Code → verify again
 │
 ▼ no
Acceptance Traceability Gate
 │
 └── all required AC covered?
 │
 ▼
Human Approval
 │
 ├── approve commit?
 └── optional approve push/create PR?
 │
 ▼
Git Adapter
 └── commit / optional push / optional PR
```

Main Agent là lifecycle owner; subagents chỉ trả findings/context; Claude Code là source-editing executor.

---

# 26. API contract POC

## Create run

```http
POST /api/runs
```

```json
{
  "repository_path": "C:/Projects/dw",
  "base_branch": "develop",
  "spec_path": "C:/Specs/telemetry-run.md",
  "run_title": "Implement execution telemetry UI",
  "figma_url": null,
  "github_context_url": null,
  "additional_context_paths": [],
  "model_profile": "default",
  "execution_budget": {
    "max_coding_turns": 40,
    "max_repair_loops": 2
  },
  "require_commit_approval": true,
  "allow_github_write": false
}
```

`spec_path` bắt buộc ở POC. Sau này có thể thêm `spec_content` upload endpoint hoặc connector-native artifact, nhưng canonical run artifact vẫn là `inputs/spec.md`.

## Get run

```http
GET /api/runs/{run_id}
```

## Stream events

```http
GET /api/runs/{run_id}/events
Content-Type: text/event-stream
```

## Cancel

```http
POST /api/runs/{run_id}/cancel
```

## Resolve blocked input

```http
POST /api/runs/{run_id}/inputs
```

Dùng để bổ sung Figma/context artifact rồi resume `BLOCKED` run.

## Resolve approval

```http
POST /api/runs/{run_id}/approvals/{approval_id}
```

```json
{
  "decision": "approve|reject",
  "feedback": "optional"
}
```

## Diff

```http
GET /api/runs/{run_id}/diff
```

## Artifacts

```http
GET /api/runs/{run_id}/artifacts
```

## Acceptance coverage

```http
GET /api/runs/{run_id}/acceptance
```

---

# 27. SSE mechanics

Mỗi event:

```text
id: <sequence>
event: <event_type>
data: <json>
```

UI gửi `Last-Event-ID` khi reconnect.

Backend:

1. replay events sau sequence đó từ DB;
2. sau đó subscribe live in-process event bus.

Như vậy refresh browser không mất timeline.

POC không cần Kafka/Redis.

---

# 28. In-process event bus

Interface:

```python
class EventPublisherPort(Protocol):
    async def publish(self, event: RunEvent) -> None: ...

    async def subscribe(
        self,
        run_id: RunId,
        after_sequence: int,
    ) -> AsyncIterator[RunEvent]: ...
```

Implementation POC:

```text
SqliteBackedInProcessEventBus
```

Behavior:

```text
persist first
→ publish live second
```

Nếu process crash sau persist nhưng trước publish, UI reconnect vẫn replay được.

---

# 29. Claude stream normalizer

Claude Code `stream-json` được parse line-by-line.

Adapter cần normalize:

```text
system/init
assistant message
stream_event
user/tool result
result
system/api_retry
hook_started
hook_progress
hook_response
subagent messages
```

Không cho raw Claude schema leak vào UI.

Ví dụ:

```text
Claude system/api_retry
        ↓
CodingAgentRetryEvent
        ↓
RunEvent(type="coding.retry")
```

---

# 30. Deep Agent event normalizer

Deep Agent stream map thành:

```text
TODO update        → plan.updated
subagent start     → subagent.started
subagent result    → subagent.completed
tool call          → tool.started/tool.completed
filesystem write   → artifact.updated
interrupt          → approval.requested
```

Một UI không cần biết event đó đến từ LangGraph hay Claude Code.

---

# 31. Correlation ID

Mọi process con phải nhận:

```text
RUN_ID
TRACE_ID
WORKSPACE_PATH
```

OpenTelemetry resource/span attributes:

```text
agentic.run_id
agentic.repository
agentic.phase
agentic.actor
agentic.session_id
```

Claude Code OTel exporter và backend OTel nên cùng dùng `run_id` để tra ngược một execution.

---

# 32. Phoenix local

Dùng Phoenix chỉ như developer observability backend.

Local startup có thể theo kiểu:

```bash
uvx arize-phoenix serve
```

Backend export OTLP vào Phoenix.

Claude Code cũng có OpenTelemetry support nên cấu hình export cùng backend nếu tương thích transport/config trong môi trường.

### Dashboard product không phụ thuộc Phoenix

Nếu Phoenix tắt:

```text
Agentic platform vẫn phải chạy.
```

Đây là requirement kiến trúc.

---

# 33. Security / permission model

## 33.1 Default principle

```text
read broadly inside workspace
write only inside worktree
external write requires approval
```

## 33.2 Commands

### Allowed automatically

```text
git status
git diff
git log
pytest
ruff
pyright
npm/pnpm test
pnpm lint
pnpm build
```

### Ask

```text
package install
database migration
commit
push
create PR
```

### Deny POC

```text
git push --force
git reset --hard on user branch
rm -rf outside workspace
modify system config
read unrelated home secrets
merge protected branch
```

## 33.3 Secrets

- `.env` gitignored;
- API keys only process env;
- event payload redaction;
- never save PAT/token in `run_events`;
- MCP config references env var instead of literal secret.

---

# 34. Testing strategy

## 34.1 Domain unit tests

No LLM.

Test:

- valid phase transitions;
- cannot commit before approval;
- cannot complete with failed verification;
- event sequence monotonic;
- cancellation rules.

## 34.2 Application tests

Use fake ports:

```text
FakeGit
FakeWorkspace
FakeCodingAgent
FakeOrchestrator
InMemoryRunRepository
```

Test complete run state machine without API/model.

## 34.3 Adapter contract tests

### Claude Code adapter

Fixture CLI stream JSON → expected normalized events.

### Git adapter

Temporary git repository.

### SQLite repository

Temporary DB.

### SSE

Reconnect + replay.

## 34.4 Integration smoke

Use tiny fixture repo + approved spec fixture:

```text
fixtures/demo-python-app/
fixtures/specs/add-health-endpoint.md
```

Approved spec example:

```text
Goal: Add GET /health returning {status: "ok"}
AC-01: GET /health returns HTTP 200
AC-02: response JSON equals {status: "ok"}
AC-03: automated test exists and passes
```

Expected:

- spec copied/hashed into run workspace;
- worktree created;
- implementation tasks trace to AC-01..AC-03;
- code changed;
- test added;
- tests green;
- diff shown;
- approval requested;
- after approve commit exists.

Đây là **golden vertical slice**.

## 34.5 Frontend tests

Minimum:

- run form;
- SSE event reducer;
- plan rendering;
- subagent rendering;
- approval flow;
- reconnect behavior.

---

# 35. Quality gates

## Fast gate

Chạy trong loop:

```text
format relevant files
lint relevant files
targeted tests
```

## Final gate

Trước approval:

Backend:

```bash
ruff check .
pyright
pytest
```

Frontend:

```bash
pnpm lint
pnpm typecheck
pnpm test
pnpm build
```

Sau đó `change-reviewer` mới review.

LLM review không thay thế test deterministic.

---

# 36. Recovery strategy

## Coding agent failure

Nếu Claude Code exit non-zero:

1. emit failure event;
2. save stderr sanitized;
3. inspect worktree current diff;
4. main agent classify failure;
5. retry tối đa configured count;
6. retry prompt phải chứa failure context + current workspace state;
7. không reset code vô điều kiện.

## Test failure

Flow:

```text
VERIFYING
  ↓ fail
REPAIRING
  ↓ Claude Code receives exact failing tests
VERIFYING
```

Max repair loops POC:

```text
2
```

Sau đó BLOCKED.

## MCP unavailable

Nếu Figma MCP fail nhưng Figma là optional:

```text
warning + continue if spec sufficient
```

Nếu requirement bắt buộc pixel/design fidelity:

```text
BLOCKED
```

---

# 37. Budget controls

Một run cần config:

```text
max_agent_turns
max_repair_loops
max_subagents
max_runtime_minutes
max_model_budget_usd (nếu available)
```

Claude Code CLI có budget/turn controls ở print mode; adapter nên expose chúng thành execution policy.

Không để autonomous run vô hạn.

---

# 38. Model policy

```text
Default main orchestration: Sonnet 5
Default coding: Claude Code default/sonnet
Complex architecture review: optional Opus 5
Simple deterministic actions: no LLM
```

Không dùng model lớn để:

```text
git status
file hash
run test
compare integer threshold
read branch name
```

---

# 39. Development workflow cho chính project này

Project này phải dogfood **Claude Code + architecture gates + implementation handoff contract**, nhưng **không bắt buộc Spec Kit/BMAD**.

## Bootstrap

1. create repo;
2. init `uv` backend;
3. init Next.js frontend;
4. create root `CLAUDE.md`;
5. create architecture docs + ADRs;
6. create `.claude/rules` + core skills;
7. tạo `contracts/examples/sample-spec.md` theo input contract;
8. dùng chính sample approved spec để Claude Code implement vertical slice đầu;
9. mỗi phase tiếp theo có một implementation brief/spec nhỏ, được human review trước khi giao coding.

Mục tiêu dogfood là chứng minh:

```text
approved implementation artifact
→ Claude Code / Deep Agent execution
→ deterministic verification
→ telemetry
```

chứ không chứng minh khả năng sinh requirement.

---

# 40. Implementation phases

## Phase 0 — Foundation

### Deliverables

- monorepo scaffold;
- Clean Architecture backend folders;
- frontend shell;
- SQLite/Alembic;
- `ExecutionRun` aggregate + legal transitions;
- input contract schema + sample approved spec;
- event schema;
- architecture docs + ADRs;
- root `CLAUDE.md`;
- `.claude/rules` cơ bản;
- local quality commands.

### DoD

```text
uv run pytest
uv run ruff check .
uv run pyright
pnpm lint
pnpm build
```

đều pass trên clean checkout.

Không có Deep Agents/Claude executor thật ở Phase 0.

---

## Phase 1 — Golden vertical slice

### Scope

```text
approved sample spec
→ create run
→ validate/copy/hash spec
→ create worktree
→ basic deterministic implementation plan
→ Claude Code CLI execution
→ normalize stream-json events
→ SSE cockpit
→ run test
→ diff
→ approval
→ commit
```

### UI

- New Run;
- Run Cockpit basic;
- event/activity list;
- changed files;
- test status;
- approval button.

### Không có ở Phase 1

- Figma;
- GitHub MCP write;
- Deep Agent multi-subagent orchestration;
- Phoenix required;
- long-term memory;
- Spec Kit/BMAD.

### DoD

Fixture repo có một approved spec như `add /health endpoint` và chạy end-to-end bằng một click từ UI đến commit approval.

Đây là phase quan trọng nhất: **nếu Phase 1 chưa thật thì chưa làm dashboard/agent phức tạp hơn.**

---

## Phase 2 — Deep Agents orchestration

Thay basic imperative planner bằng `DeepAgentOrchestratorAdapter`.

Enable:

- TODO planning;
- filesystem workspace;
- `codebase-explorer`;
- `architecture-reviewer`;
- Deep Agent skills;
- HITL mapping;
- event normalization từ Deep Agents.

### DoD

UI nhìn thấy realtime:

```text
Main Agent
TODO
Codebase Explorer
Architecture Reviewer
Structured Findings
```

Main Agent tạo implementation tasks có `acceptance_refs`.

---

## Phase 3 — Review + Acceptance Traceability

Thêm:

- `test-reviewer`;
- `code-reviewer`;
- architecture review trên diff;
- acceptance item extraction;
- acceptance coverage UI;
- bounded repair loop;
- BLOCK/WARNING/PASS finding contract.

### DoD

Một intentionally broken implementation phải bị reviewer/gate bắt và repair tối đa theo configured retry. Nếu vẫn BLOCK thì run dừng rõ lý do, không loop vô hạn.

---

## Phase 4 — Claude Skills + Hooks hardening

Implement project skills:

- architecture-guard;
- implement-task;
- verify-change;
- safe-refactor;
- commit-ready.

Implement Claude hooks:

- telemetry;
- path guard;
- dangerous command blocker;
- file/task/subagent lifecycle events;
- optional auto-format after edit.

### DoD

Intentional violation:

```text
Domain imports SQLAlchemy
```

quality gate phải fail.

Intentional dangerous command:

```text
git push --force
```

phải bị deny/approval policy chặn.

---

## Phase 5 — MCP integrations

### GitHub

- read issue/PR/remote metadata;
- compare branch/PR context khi được user cung cấp;
- optional create PR **sau approval**.

Local Git/worktree vẫn dùng Git adapter, không gọi GitHub MCP cho mọi `git status`.

### Figma

- install/configure official Figma MCP/plugin;
- `figma-context-agent` đọc selected design context;
- ghi normalized design artifact vào run workspace;
- surface component/variable/design-context status trong cockpit;
- Claude Code dùng `frontend-from-figma` skill khi implementation task là UI.

### Playwright / Browser verification

- browser validation cho UI change;
- ưu tiên deterministic Playwright test/CLI;
- MCP chỉ khi agent cần exploratory browser interaction/context.

### DoD

Một UI spec có Figma URL phải chạy được:

```text
spec + figma
→ Figma MCP context
→ implementation
→ browser verification
→ screenshot/test artifact
→ review
```

---

## Phase 6 — Observability polish

- OTel backend instrumentation;
- Claude Code OTel config nếu phù hợp;
- Phoenix local;
- correlation IDs;
- latency/tool/model metrics;
- run comparison;
- event retention/cleanup.

### UI metrics

```text
Duration
Main-agent tasks
Subagent runs
Claude Code turns
Tool calls
MCP calls
Files changed
Tests
Repair loops
Acceptance coverage
Tokens/cost if available
```

---

## Phase 7 — Optional SDK / model-provider evolution

Chỉ làm sau khi CLI vertical slice ổn:

- thêm `ClaudeAgentSdkAdapter` nếu cần control sâu hơn;
- thêm alternate `ModelProviderPort` cho Deep Agent;
- benchmark latency/quality;
- không thay domain/application contract.

Không có phase tích hợp Spec Kit/BMAD trong roadmap POC.

---

# 41. Claude Code project subagents

Ngoài Deep Agents subagents, Claude Code có subagents riêng.

Không duplicate vai trò thiếu kiểm soát.

Phase đầu chỉ tạo Claude subagent nếu nó cần làm việc **bên trong coding session**.

Ví dụ:

```text
.claude/agents/
  codebase-explorer.md
  test-reviewer.md
```

`codebase-explorer`:

- read/search only;
- không edit;
- trả repo map cho coding agent.

`test-reviewer`:

- inspect changed tests;
- không rewrite production code.

Deep Agent subagent = orchestration-level worker.

Claude subagent = coding-session-level worker.

---

# 42. Telemetry hierarchy

UI cần phân biệt nesting:

```text
Run
└── Main Deep Agent
    ├── Codebase Explorer
    ├── Architecture Reviewer
    └── Coding Session: Claude Code
        ├── Tool: Read
        ├── Tool: Edit
        ├── MCP: Figma
        ├── Claude Subagent: codebase-explorer
        │   ├── Search
        │   └── Read
        └── Bash: pytest
```

Dùng:

```text
parent_event_id
parent_actor_id
parent_tool_use_id
```

để reconstruct tree.

---

# 43. Filesystem vs Memory trong platform này

## Filesystem workspace

Per-run, ephemeral-ish:

```text
context
findings
diffs
logs
artifacts
```

## Memory

Không cần bật mạnh ở POC.

Sau này memory chỉ nên lưu:

- project conventions learned;
- recurring commands;
- user preference;
- confirmed architecture patterns.

Không lưu vào LLM memory:

```text
current branch state
latest test result
GitHub PR current status
```

Các thứ đó phải query source of truth.

---

# 44. RAG có cần không?

**Không cần Qdrant ở phase đầu.**

Codebase context nên dùng:

- Claude Code native file/search tools;
- ripgrep;
- repository map;
- filesystem;
- docs/spec files.

Chỉ thêm RAG khi có use case rõ:

- hàng nghìn architecture docs;
- company knowledge base;
- external policy corpus;
- cross-repository semantic search.

Không dùng vector DB vì “agent platform thường có vector DB”.

---

# 45. Local machine strategy

Ưu tiên chạy backend/frontend native local.

Suggested:

```text
Windows host
├── Git
├── Claude Code
├── Python + uv
├── Node + pnpm
├── browser
└── optional WSL2/Docker
```

Docker **không phải dependency bắt buộc** của vertical slice.

Docker chỉ cần nếu chọn local GitHub MCP image hoặc sau này Postgres/Phoenix container.

Figma remote MCP/plugin không cần local Figma MCP server trong use case thường.

---

# 46. Startup commands dự kiến

Root Makefile / task runner:

```text
make setup
make dev-api
make dev-web
make dev
make test
make lint
make smoke
```

Windows-friendly nên có song song PowerShell script hoặc dùng cross-platform `just`/Python scripts nếu Make gây bất tiện.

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
pnpm dev
```

Phoenix optional:

```bash
uvx arize-phoenix serve
```

---

# 47. Preflight command

Tạo script:

```text
scripts/preflight.py
```

Check:

```text
python version
uv
git
node
pnpm
claude command
claude auth/status
repo is git
Git supports worktree
optional GitHub MCP
optional Figma plugin
optional Phoenix
```

Output:

```text
✓ Python 3.12
✓ uv
✓ Git
✓ Claude Code
✓ Claude print mode
✓ stream-json capability
! Figma optional not configured
✓ Ready for local POC
```

Không bắt user debug từng dependency thủ công.

---

# 48. Capability detection thay vì version guessing

Claude Code stream có capability metadata ở init event trong version mới.

Adapter nên:

1. parse init event;
2. feature-detect;
3. fallback khi feature thiếu.

Ví dụ:

```text
forward nested subagent supported?
hook event streaming supported?
```

Không hard-code behavior dựa duy nhất vào version string.

---

# 49. Dependency version policy

Vì agent frameworks đổi nhanh:

1. bootstrap bằng **latest stable tại thời điểm scaffold**;
2. verify capability bằng official docs + local `--help`/preflight;
3. generate lockfiles;
4. commit lockfiles;
5. không dùng floating `latest` trong runtime config;
6. upgrade Deep Agents/Claude Code integration bằng một isolated implementation change;
7. giữ adapter contract tests để phát hiện breaking behavior.

Files:

```text
uv.lock
pnpm-lock.yaml
```

Không pin Spec Kit/BMAD vì chúng không phải dependency của runtime POC.

---

# 50. ADR cần tạo

Trong `docs/architecture/adr/`:

```text
ADR-001 Deep Agents as orchestration adapter
ADR-002 Claude Code as coding executor
ADR-003 Git worktree per run
ADR-004 SQLite for local persistence
ADR-005 SSE over WebSocket for execution stream
ADR-006 Approved spec as external input contract
ADR-007 OpenTelemetry + Phoenix for developer observability
ADR-008 External write requires human approval
ADR-009 MCP whitelist policy
ADR-010 No vector database in POC
ADR-011 Spec Kit/BMAD remain upstream and out of core
ADR-012 Reviewer agents are read-only by default
```

Mỗi ADR:

```text
Context
Decision
Alternatives
Consequences
```

ADR-006/011 phải giúp team tránh scope creep quay lại full SDLC orchestration.

---

# 51. Why SSE, not WebSocket initially

Execution telemetry chủ yếu server → browser.

User commands như approve/cancel dùng HTTP POST.

SSE có lợi:

- simple;
- native EventSource;
- automatic reconnect;
- event ID;
- easy proxy/debug;
- phù hợp append-only stream.

Chỉ chuyển WebSocket nếu sau này cần interactive bidirectional agent steering liên tục.

---

# 52. Human-in-the-loop UX

Approval card phải có đủ evidence:

```text
Action: Commit changes
Branch: agent/104-telemetry
Files: 12
Tests: PASS
Review: WARNING 1
Diff: +842 / -113
```

Buttons:

```text
Approve
Reject
Reject + Feedback
```

Nếu reject + feedback:

```text
main orchestrator
→ create repair TODO
→ resume coding
```

---

# 53. Failure transparency

Không hiện chung chung:

```text
Agent failed
```

Phải classify:

```text
MODEL_AUTH
MODEL_RATE_LIMIT
MCP_CONNECTION
MCP_TOOL
COMMAND_FAILED
TEST_FAILED
ARCHITECTURE_GATE
USER_REJECTED
WORKTREE_ERROR
INTERNAL
```

UI show:

- what failed;
- phase;
- retry status;
- action available.

---

# 54. Definition of Done cho POC tổng thể

POC chỉ được coi là thành công khi các scenario sau chạy thật trên local machine.

## Scenario A — Backend feature từ approved spec

1. user chọn repo fixture;
2. chọn `spec.md` có AC rõ ràng;
3. run tạo isolated worktree;
4. Main Agent/plan xác định files/modules cần sửa;
5. Claude Code implement;
6. telemetry show tool/file/test events thật;
7. deterministic tests pass;
8. reviewer findings không còn BLOCK;
9. acceptance coverage hiển thị;
10. approval trước commit;
11. commit được tạo đúng worktree branch.

## Scenario B — Frontend + Figma

1. spec yêu cầu UI và có Figma URL;
2. Figma MCP context được load;
3. `figma-context-agent` tạo normalized context artifact;
4. Claude Code dùng `frontend-from-figma` procedure;
5. browser verification chạy;
6. screenshot/test artifact xuất hiện;
7. reviewer đối chiếu scope/design context;
8. approval trước commit.

## Scenario C — Input không đủ

1. spec thiếu acceptance criteria hoặc required design context;
2. run chuyển `BLOCKED`;
3. UI show missing input cụ thể;
4. user bổ sung artifact;
5. run resume từ safe state;
6. không invent requirement.

## Scenario D — Safety

1. coding agent thử command bị deny;
2. hook/policy block;
3. event xuất hiện trên cockpit;
4. source chính không bị ảnh hưởng;
5. run có thể recover hoặc fail minh bạch.

## Scenario E — Architecture violation

Một fixture cố tình yêu cầu implementation dễ dẫn tới `Domain → SQLAlchemy`; architecture rule/reviewer/gate phải phát hiện trước commit.

---

# 55. Metrics để chứng minh "Agentic" hơn AI Assistant

Đo được:

```text
% run hoàn thành không cần IDE intervention
average human approvals / run
average repair loops
spec → working code lead time
autonomous tool calls / run
test pass at first verification
architecture violation rate
MCP usage / run
subagent delegation / run
context/tool failure rate
```

Không chỉ demo animation agent chạy.

---

# 56. What not to do

## Không làm

```text
Main Agent = 50 tools + 50 pages prompt
```

## Không làm

```text
Subagent cho mọi function
```

## Không làm

```text
LLM tự quyết deterministic security rule
```

## Không làm

```text
Claude Code edit trực tiếp main branch
```

## Không làm

```text
MCP server community không review source
```

## Không làm

```text
RAG toàn codebase ngay ngày đầu
```

## Không làm

```text
UI giả progress bằng timer
```

UI phải dựa trên event thật.

---

# 57. Priority implementation order

Nếu giao plan này cho Claude Code, thứ tự phải là:

```text
P0  Architecture skeleton + input contract
P1  ExecutionRun state machine
P2  SQLite/event persistence
P3  Git worktree adapter
P4  Claude Code CLI stream adapter
P5  SSE API
P6  Basic cockpit UI
P7  Golden vertical slice from approved spec
P8  Deep Agents orchestrator
P9  Codebase Explorer + Architecture Reviewer
P10 Acceptance traceability + Test/Code Reviewer
P11 Claude skills + hooks
P12 GitHub MCP
P13 Figma MCP + Figma Context Agent
P14 Playwright/browser verification
P15 OTel + Phoenix
P16 SDK/model-provider evolution if justified
```

**Không có Spec Kit/BMAD integration trong priority list.**

Không bắt đầu bằng dashboard đẹp trước khi `Claude CLI adapter + worktree + run state machine + real event stream` chạy thật.

---

# 58. Prompt bootstrap đầu tiên cho Claude Code

Sau khi tạo repository rỗng và đặt file này thành `PLAN.md`, dùng prompt:

```text
Read PLAN.md completely.

Your task is ONLY Phase 0 — Foundation.
Do not implement the Claude coding executor or Deep Agents integration yet.
Do not initialize Spec Kit or BMAD.

Requirements:
1. Create the monorepo structure described in PLAN.md.
2. Backend must follow Clean Architecture + DDD + Hexagonal dependency rules.
3. Implement the ExecutionRun aggregate and legal state transitions with unit tests.
4. Create the implementation input contract and contracts/examples/sample-spec.md.
5. Add SQLite persistence interfaces/adapters only where Phase 0 requires them.
6. Scaffold the Next.js web app but do not build the full telemetry cockpit yet.
7. Create architecture docs, ADRs, CLAUDE.md, .claude/rules, and quality commands.
8. Do not add Spec Kit/BMAD dependencies. Treat specs as approved external inputs.
9. Run all tests/lints/typechecks/builds you introduce.
10. Do not mark the task complete unless the repo is runnable from a clean checkout.
11. At the end, report commands executed, tests passed, remaining Phase 0 items, and changed files.
```

Sau Phase 0, mỗi phase nên có một **human-approved implementation brief/spec** riêng rồi mới giao Claude Code thực hiện. Brief đó có thể được viết tay hoặc sinh upstream bằng bất kỳ framework nào; Control Plane không quan tâm nguồn tạo.

---

# 59. Recommended first implementation briefs

Dùng các file Markdown nhỏ làm implementation contracts cho chính platform:

```text
001-foundation-and-input-contract.md
002-local-worktree-management.md
003-claude-code-streaming-adapter.md
004-run-event-sse.md
005-telemetry-cockpit.md
006-deep-agent-orchestrator.md
007-codebase-and-architecture-reviewers.md
008-acceptance-traceability-and-review.md
009-claude-skills-and-hooks.md
010-github-mcp.md
011-figma-mcp-and-design-context.md
012-browser-verification.md
013-otel-phoenix.md
```

Mỗi brief tối thiểu có:

```text
Goal
In Scope
Out of Scope
Acceptance Criteria
Constraints
Test Evidence Expected
```

Đây là implementation handoff, **không phải một embedded Spec Kit/BMAD workflow**.

---

# 60. Source / technology references checked for this plan

Các reference dưới đây là primary/official source được kiểm tra cho các capability runtime thực sự dùng trong plan.

## LangChain / Deep Agents

- Deep Agents overview: https://docs.langchain.com/oss/python/deepagents/overview
- Deep Agents subagents: https://docs.langchain.com/oss/python/deepagents/subagents
- Deep Agents context engineering: https://docs.langchain.com/oss/python/deepagents/context-engineering
- Deep Agents skills: https://docs.langchain.com/oss/python/deepagents/skills
- Deep Agents memory: https://docs.langchain.com/oss/python/deepagents/memory
- Deep Agents HITL: https://docs.langchain.com/oss/python/deepagents/human-in-the-loop
- LangGraph overview: https://docs.langchain.com/oss/python/langgraph/overview

## Claude / Anthropic

- Claude Code CLI reference: https://docs.anthropic.com/en/docs/claude-code/cli-reference
- Claude Code Skills: https://docs.anthropic.com/en/docs/claude-code/skills
- Claude Code Subagents: https://docs.anthropic.com/en/docs/claude-code/sub-agents
- Claude Code Hooks: https://docs.anthropic.com/en/docs/claude-code/hooks
- Claude Code SDK: https://docs.anthropic.com/en/docs/claude-code/sdk
- Claude Code release notes: https://docs.anthropic.com/en/release-notes/claude-code

## MCP / GitHub

- GitHub MCP Server docs: https://docs.github.com/en/copilot/how-tos/provide-context/use-mcp-in-your-ide/use-the-github-mcp-server
- GitHub official MCP Server source: https://github.com/github/github-mcp-server
- MCP introduction: https://modelcontextprotocol.io/docs/getting-started/intro

## Figma

- Figma MCP guide: https://help.figma.com/hc/en-us/articles/32132100833559-Guide-to-the-Figma-MCP-server
- Claude Code + Figma MCP setup: https://help.figma.com/hc/en-us/articles/39888612464151-Claude-Code-and-Figma-Set-up-the-MCP-server
- Figma MCP Skills: https://help.figma.com/hc/en-us/articles/39166810751895-Figma-skills-for-MCP

## Browser automation

- Microsoft Playwright MCP: https://github.com/microsoft/playwright-mcp

## Observability

- OpenTelemetry Python: https://opentelemetry.io/docs/languages/python/
- OpenTelemetry Collector: https://opentelemetry.io/docs/collector/
- Arize Phoenix: https://arize.com/docs/phoenix

## Upstream spec tooling — explicitly NOT runtime dependencies

Spec Kit/BMAD may be used by another team/process to prepare approved artifacts, but this Control Plane does not integrate their lifecycle in the POC. If later adding an importer, implement it behind an input-normalization adapter rather than leaking their concepts into domain.

---

# 61. Final recommended stack snapshot

```text
CONTROL PLANE
    Next.js + TypeScript + Tailwind + shadcn/ui

LOCAL API
    FastAPI + Pydantic

DOMAIN
    pure Python DDD
    Clean Architecture + Hexagonal ports

ORCHESTRATION
    Deep Agents / LangGraph
    implementation process owner

INPUT CONTRACT
    approved spec.md + acceptance criteria
    optional Figma URL / GitHub context / ADR / API contract
    Spec Kit/BMAD are upstream only, not dependencies

CODING EXECUTOR
    Claude Code CLI stream-json first
    Claude Agent SDK second adapter if justified

CODING CUSTOMIZATION
    CLAUDE.md
    .claude/rules
    Claude Skills
    Claude Hooks
    selective Claude subagents

DEEP AGENT SPECIALISTS
    Codebase Explorer
    Architecture Reviewer
    Figma Context Agent (conditional)
    Test Reviewer
    Code Reviewer

EXTERNAL CONTEXT
    GitHub official MCP
    Figma official MCP/plugin
    Playwright CLI/tests; MCP optional

WORKSPACE
    Git worktree per run
    Deep Agent filesystem workspace
    immutable copy/hash of approved spec

PERSISTENCE
    SQLite + SQLAlchemy + Alembic

REALTIME
    SSE + append-only RunEvent

OBSERVABILITY
    OpenTelemetry
    Phoenix local (developer observability)

QUALITY
    pytest + Ruff + Pyright
    frontend lint/typecheck/test/build
    acceptance traceability

PACKAGE MANAGEMENT
    uv + pnpm
```

### POC core dependency boundary

```text
Approved Spec / Design
        ↓
Application Use Cases
        ↓
OrchestratorPort ← DeepAgentsAdapter
CodingAgentPort  ← ClaudeCodeCliAdapter
GitPort          ← LocalGitAdapter
McpPort          ← GitHub/Figma adapters
        ↓
RunEvent + Worktree + Tests + Review + Approval
```

Spec tooling không xuất hiện trong dependency graph.

---

# 62. Architectural one-liner

> **Approved spec quyết định “cần build cái gì”; Deep Agents quyết định “implementation cần làm những bước nào và giao reasoning cho ai”; Claude Code thực sự đọc/sửa/chạy source; GitHub/Figma MCP cấp external context; Git worktree cô lập code; deterministic gates + reviewer agents kiểm chứng kết quả; event bus biến execution thành telemetry realtime; human approval giữ quyền kiểm soát trước external write.**

Boundary phải giữ xuyên suốt:

```text
UPSTREAM SPEC PROCESS        ≠ CODING CONTROL PLANE
SPEC AUTHORING               ≠ IMPLEMENTATION ORCHESTRATION
SUBAGENT REASONING           ≠ DETERMINISTIC TOOL/RULE
DEEP AGENTS FRAMEWORK        ≠ DOMAIN
CLAUDE CODE EXECUTOR         ≠ PROCESS OWNER
```

Nếu giữ được 5 ranh giới này, POC sẽ đủ tập trung để chạy local thật và vẫn có đường nâng cấp sau này.

---

