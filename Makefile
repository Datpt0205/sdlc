# Cross-platform dùng scripts/*.ps1 trên Windows nếu make không tiện.
.PHONY: setup dev-api dev-web test lint smoke preflight

setup:
	cd apps/api && uv sync
	cd apps/web && pnpm install

dev-api:
	cd apps/api && uv run uvicorn agentic_platform.main:app --reload --port 8000

dev-web:
	cd apps/web && pnpm dev

test:
	cd apps/api && uv run pytest
	cd apps/web && pnpm test

lint:
	cd apps/api && uv run ruff check . && uv run mypy src
	cd apps/web && pnpm lint && pnpm typecheck

smoke:
	cd apps/api && uv run pytest tests/e2e -q

preflight:
	python scripts/preflight.py
