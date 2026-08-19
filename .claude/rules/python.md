# Rules — Python (apps/api)

- Python 3.11+, full type hints; `uv run mypy src` must stay green.
- Ruff for lint + format (`uv run ruff check .`, `uv run ruff format .`).
- Async-first in application/adapters (FastAPI, event bus, subprocess streaming).
- dataclasses (frozen where possible) in domain; Pydantic v2 only in
  adapters/inbound DTO and infrastructure config.
- No `print` — use `logging`. No bare `except:` — catch specific errors.
- New dependencies: add via `uv add`, keep `uv.lock` committed, no floating "latest".
