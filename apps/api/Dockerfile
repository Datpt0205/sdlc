# Backend API — Local Agentic Coding Control Plane
FROM python:3.12-slim

# git cần cho worktree/commit; curl cho healthcheck
RUN apt-get update \
    && apt-get install -y --no-install-recommends git curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

COPY . .
RUN uv sync --frozen --no-dev

ENV DATA_DIR=/data \
    WORKTREE_DIR=/worktrees \
    CORS_ORIGINS=http://localhost:3000 \
    CODING_AGENT=mock

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD curl -fsS http://localhost:8000/api/health || exit 1

CMD ["uv", "run", "--no-dev", "uvicorn", "agentic_platform.main:app", "--host", "0.0.0.0", "--port", "8000"]
