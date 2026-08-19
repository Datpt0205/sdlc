"""Settings — env/.env qua pydantic-settings. Secret chỉ sống ở process env."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _repo_root() -> Path:
    # apps/api/src/agentic_platform/infrastructure/config.py → repo root
    return Path(__file__).resolve().parents[5]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    coding_agent: str = "mock"  # mock | claude_cli
    claude_bin: str = "claude"

    # Orchestrator (P8): "simple" deterministic | "deep_agents" (cần model API key)
    orchestrator: str = "simple"
    # LangChain init_chat_model format: openai:gpt-4.1 | anthropic:claude-sonnet-4-5 | ...
    orchestrator_model: str = "openai:gpt-4.1"
    openai_api_key: str | None = None
    # OpenAI-compatible gateway (vd: https://portal.example.vn/ai-gateway/v1)
    openai_base_url: str | None = None
    anthropic_api_key: str | None = None

    # P12/P13 — external context (read-only; write luôn qua approval, ADR-008/009)
    github_token: str | None = None
    figma_token: str | None = None

    # P14 — browser verification (Playwright test/CLI, không phải MCP)
    browser_verification: bool = True
    browser_timeout_seconds: int = 600

    # P15 — developer observability (Phoenix: uvx arize-phoenix serve)
    otel_enabled: bool = False
    otel_endpoint: str = "http://localhost:6006/v1/traces"
    data_dir: str = ".local-data"
    worktree_dir: str = ".local-worktrees"
    max_repair_loops: int = 2
    max_coding_turns: int = 40
    max_runtime_minutes: int = 30
    coding_timeout_seconds: int = 1800
    test_timeout_seconds: int = 300
    cors_origins: str = "http://localhost:3000"

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else _repo_root() / p

    @property
    def worktree_path(self) -> Path:
        p = Path(self.worktree_dir)
        return p if p.is_absolute() else _repo_root() / p

    @property
    def database_url(self) -> str:
        db_file = self.data_path / "control-plane.db"
        return f"sqlite:///{db_file.as_posix()}"
