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
