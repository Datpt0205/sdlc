# Rules — domain layer (apps/api/src/agentic_platform/domain/**)

- Domain must not import FastAPI, SQLAlchemy, LangChain, Deep Agents, Anthropic,
  Pydantic, MCP SDK, subprocess, httpx — stdlib only.
- Entities contain business invariants only; no I/O, no direct clock/env access.
- External I/O goes through application ports.
- Domain errors are framework-independent (`domain/*/errors.py`).
- State transitions live in the aggregate (`ExecutionRun.transition_to`), never in
  adapters or route handlers.
- Every new invariant needs a unit test in `tests/unit/`.
