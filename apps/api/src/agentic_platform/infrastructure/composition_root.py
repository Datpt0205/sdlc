"""Composition root — nơi DUY NHẤT nối domain/application với adapters."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from datetime import UTC, datetime

from agentic_platform.adapters.outbound.claude_code.cli_adapter import (
    ClaudeCodeCliAdapter,
)
from agentic_platform.adapters.outbound.eventbus.sqlite_bus import (
    SqliteBackedInProcessEventBus,
)
from agentic_platform.adapters.outbound.figma.rest_context import (
    FigmaRestContextAdapter,
)
from agentic_platform.adapters.outbound.filesystem.workspace import LocalRunWorkspace
from agentic_platform.adapters.outbound.git.local_git import LocalGitAdapter
from agentic_platform.adapters.outbound.github.rest_context import (
    GitHubRestContextAdapter,
)
from agentic_platform.adapters.outbound.mock_coding.mock_adapter import (
    MockCodingAgentAdapter,
)
from agentic_platform.adapters.outbound.orchestrator.simple_planner import (
    SimplePlannerOrchestrator,
)
from agentic_platform.adapters.outbound.persistence.repositories import (
    SqliteAcceptanceRepository,
    SqliteApprovalRepository,
    SqliteEventRepository,
    SqliteRunRepository,
)
from agentic_platform.adapters.outbound.reviewers.deterministic import (
    default_reviewers,
)
from agentic_platform.adapters.outbound.tests_runner.browser_verifier import (
    PlaywrightBrowserVerifier,
)
from agentic_platform.adapters.outbound.tests_runner.subprocess_runner import (
    SubprocessTestRunner,
)
from agentic_platform.application.ports import CodingAgentPort
from agentic_platform.application.use_cases.create_run import CreateRunUseCase
from agentic_platform.application.use_cases.pipeline import RunPipeline
from agentic_platform.application.use_cases.queries import RunQueries
from agentic_platform.infrastructure.config import Settings
from agentic_platform.infrastructure.db import create_db

logger = logging.getLogger(__name__)


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class RunTaskManager:
    """Asyncio task registry cho pipeline chạy nền."""

    def __init__(self, pipeline: RunPipeline) -> None:
        self._pipeline = pipeline
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def _schedule(self, run_id: str, coro) -> None:  # type: ignore[no-untyped-def]
        existing = self._tasks.get(run_id)
        if existing and not existing.done():
            raise RuntimeError(f"Run {run_id} đang có task chạy")
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks[run_id] = task
        task.add_done_callback(lambda t: self._log_result(run_id, t))

    @staticmethod
    def _log_result(run_id: str, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            logger.info("Run %s task cancelled", run_id)
        elif task.exception():
            logger.error("Run %s task error: %s", run_id, task.exception())

    def start_pipeline(self, run_id: str) -> None:
        self._schedule(run_id, self._pipeline.start(run_id))

    def resume_pipeline(self, run_id: str) -> None:
        self._schedule(run_id, self._pipeline.resume(run_id))

    def start_repair(self, run_id: str, feedback: str | None) -> None:
        self._schedule(run_id, self._pipeline.continue_after_rejection(run_id, feedback))

    def cancel_pipeline(self, run_id: str) -> None:
        task = self._tasks.get(run_id)
        if task and not task.done():
            task.cancel()

    async def wait(self, run_id: str) -> None:
        """Dùng trong tests/smoke: chờ pipeline nền xong."""
        task = self._tasks.get(run_id)
        if task:
            with contextlib.suppress(asyncio.CancelledError):
                await task


class Container:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.engine, self.session_factory = create_db(self.settings.database_url)

        # outbound adapters
        self.runs = SqliteRunRepository(self.session_factory)
        self.event_repo = SqliteEventRepository(self.session_factory)
        self.approvals = SqliteApprovalRepository(self.session_factory)
        self.acceptance = SqliteAcceptanceRepository(self.session_factory)
        self.event_bus = self._build_event_bus()
        self.workspace = LocalRunWorkspace(str(self.settings.data_path))
        self.git = LocalGitAdapter(str(self.settings.worktree_path))
        self.orchestrator = self._build_orchestrator()
        self.test_runner = SubprocessTestRunner(self.settings.test_timeout_seconds)
        self.coding_agent: CodingAgentPort = self._build_coding_agent()
        self.clock = SystemClock()

        # application
        self.create_run = CreateRunUseCase(
            runs=self.runs,
            git=self.git,
            workspace=self.workspace,
            events=self.event_bus,
            clock=self.clock,
        )
        self.pipeline = RunPipeline(
            runs=self.runs,
            approvals=self.approvals,
            acceptance=self.acceptance,
            workspace=self.workspace,
            git=self.git,
            orchestrator=self.orchestrator,
            coding_agent=self.coding_agent,
            test_runner=self.test_runner,
            events=self.event_bus,
            clock=self.clock,
            reviewers=default_reviewers(),
            github_context=GitHubRestContextAdapter(token=self.settings.github_token),
            figma_context=FigmaRestContextAdapter(token=self.settings.figma_token),
            browser_verifier=(
                PlaywrightBrowserVerifier(self.settings.browser_timeout_seconds)
                if self.settings.browser_verification
                else None
            ),
        )
        self.queries = RunQueries(
            runs=self.runs,
            events=self.event_repo,
            approvals=self.approvals,
            acceptance=self.acceptance,
            git=self.git,
        )
        self.tasks = RunTaskManager(self.pipeline)

    def _build_event_bus(self):  # type: ignore[no-untyped-def]
        """P15: wrap bus bằng OTel decorator nếu bật — tắt thì bus thuần."""
        bus = SqliteBackedInProcessEventBus(self.event_repo)
        from agentic_platform.infrastructure.telemetry import (
            TelemetryEventPublisher,
            build_tracer,
        )

        tracer = build_tracer(self.settings)
        if tracer is None:
            return bus
        return TelemetryEventPublisher(bus, tracer)

    def _build_orchestrator(self):  # type: ignore[no-untyped-def]
        """P8: Deep Agents orchestrator nếu bật + có key; ngược lại SimplePlanner."""
        s = self.settings
        if s.orchestrator != "deep_agents":
            return SimplePlannerOrchestrator()
        # LangChain đọc key từ os.environ — export từ .env nếu có
        if s.openai_api_key:
            os.environ.setdefault("OPENAI_API_KEY", s.openai_api_key)
        if s.openai_base_url:
            os.environ.setdefault("OPENAI_BASE_URL", s.openai_base_url)
        if s.anthropic_api_key:
            os.environ.setdefault("ANTHROPIC_API_KEY", s.anthropic_api_key)
        try:
            from agentic_platform.adapters.outbound.orchestrator.deep_agents_adapter import (
                DeepAgentsOrchestratorAdapter,
            )
        except ImportError as exc:
            logger.warning(
                "ORCHESTRATOR=deep_agents nhưng thiếu package (%s) — "
                "chạy: uv sync --extra orchestrator. Fallback SimplePlanner.",
                exc,
            )
            return SimplePlannerOrchestrator()
        provider = s.orchestrator_model.split(":", 1)[0].lower()
        if provider == "openai" and not os.environ.get("OPENAI_API_KEY"):
            logger.warning("Thiếu OPENAI_API_KEY — fallback SimplePlanner.")
            return SimplePlannerOrchestrator()
        if provider == "anthropic" and not os.environ.get("ANTHROPIC_API_KEY"):
            logger.warning("Thiếu ANTHROPIC_API_KEY — fallback SimplePlanner.")
            return SimplePlannerOrchestrator()
        logger.info("Deep Agents orchestrator: %s", s.orchestrator_model)
        return DeepAgentsOrchestratorAdapter(model=s.orchestrator_model)

    def _build_coding_agent(self) -> CodingAgentPort:
        if self.settings.coding_agent == "claude_cli":
            return ClaudeCodeCliAdapter(
                claude_bin=self.settings.claude_bin,
                timeout_seconds=self.settings.coding_timeout_seconds,
            )
        return MockCodingAgentAdapter()
