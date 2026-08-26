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
    # Backend tạo pull request: auto (có GITHUB_TOKEN → rest, không có → gh CLI)
    github_pr_backend: str = "auto"  # auto | gh | rest

    # P14 — browser verification (Playwright test/CLI, không phải MCP)
    browser_verification: bool = True
    browser_timeout_seconds: int = 600

    # Retention (PLAN.md §40 Phase 6): 0 = tắt, >0 = số ngày giữ run đã terminal
    event_retention_days: int = 0

    # P15 — developer observability (Phoenix: uvx arize-phoenix serve)
    otel_enabled: bool = False
    otel_endpoint: str = "http://localhost:6006/v1/traces"
    # Mặc định cho form New Run — human chỉ phải chọn spec + gõ intent
    default_repository_path: str = ""
    default_base_branch: str = "main"
    specs_dir: str = "fixtures/specs"

    # File env cấp cho tiến trình chạy test của repo đích (DB credentials…).
    # Không copy vào worktree — chỉ nạp vào môi trường tiến trình pytest.
    test_env_file: str = ""

    # Catalog skill/subagent/MCP cho coding session (relative với repo root)
    capabilities_dir: str = ".claude"
    mcp_config_file: str = ".mcp.json"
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
    def specs_path(self) -> Path:
        p = Path(self.specs_dir)
        return p if p.is_absolute() else _repo_root() / p

    @property
    def default_repository(self) -> str:
        """Repo mặc định; chưa cấu hình thì dùng fixture demo repo nếu có sẵn."""
        if self.default_repository_path:
            return self.default_repository_path
        fixture = self.data_path / "demo-repo"
        return str(fixture) if fixture.is_dir() else ""

    @property
    def capabilities_path(self) -> Path:
        p = Path(self.capabilities_dir)
        return p if p.is_absolute() else _repo_root() / p

    @property
    def mcp_config_path(self) -> Path:
        p = Path(self.mcp_config_file)
        return p if p.is_absolute() else _repo_root() / p

    @property
    def database_url(self) -> str:
        db_file = self.data_path / "control-plane.db"
        return f"sqlite:///{db_file.as_posix()}"
