"""Application ports — mọi ranh giới ra ngoài của use cases.

Adapter implement các Protocol này; use case test được bằng fake ports
(tests/application). Không port nào leak SDK/framework object.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Protocol

from agentic_platform.application.dto import (
    CodingAgentEvent,
    CodingExecutionRequest,
    ReviewRequest,
    ReviewResult,
    TestResult,
)
from agentic_platform.application.events import RunEvent
from agentic_platform.domain.approval.approval import ApprovalRequest
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import SpecReference
from agentic_platform.domain.planning.plan import ExecutionPlan
from agentic_platform.domain.workspace.workspace import (
    AcceptanceItem,
    ChangeSet,
    Workspace,
)


class ClockPort(Protocol):
    def now(self) -> datetime: ...


class RunRepository(Protocol):
    def add(self, run: ExecutionRun) -> None: ...
    def get(self, run_id: str) -> ExecutionRun: ...
    def save(self, run: ExecutionRun) -> None: ...
    def list_all(self) -> list[ExecutionRun]: ...


class EventRepository(Protocol):
    def append(self, event: RunEvent) -> RunEvent:
        """Persist event, gán sequence tăng dần per-run + timestamp. Append-only."""
        ...

    def list_events(
        self, run_id: str, after_sequence: int = 0, limit: int | None = None
    ) -> list[RunEvent]: ...

    def latest_of_type(self, run_id: str, event_type: str) -> RunEvent | None: ...


class ApprovalRepository(Protocol):
    def add(self, approval: ApprovalRequest) -> None: ...
    def get(self, approval_id: str) -> ApprovalRequest: ...
    def save(self, approval: ApprovalRequest) -> None: ...
    def list_for_run(self, run_id: str) -> list[ApprovalRequest]: ...


class AcceptanceRepository(Protocol):
    def replace_for_run(self, run_id: str, items: list[AcceptanceItem]) -> None: ...
    def list_for_run(self, run_id: str) -> list[AcceptanceItem]: ...
    def update_statuses(
        self,
        run_id: str,
        implementation_status: str | None = None,
        test_status: str | None = None,
        review_status: str | None = None,
    ) -> None: ...


class WorkspacePort(Protocol):
    """Run workspace trên filesystem (.local-data/runs/<id>/)."""

    def ingest_spec(self, run_id: str, spec_path: str) -> SpecReference:
        """Copy + SHA-256 approved spec vào inputs/spec.md (audit, immutable)."""
        ...

    def read_spec(self, run_id: str) -> str: ...
    def write_artifact(self, run_id: str, relative_path: str, content: str) -> str: ...


class GitPort(Protocol):
    def validate_repository(self, path: str, base_branch: str) -> None: ...
    def create_worktree(self, repo_path: str, base_branch: str, run_id: str) -> Workspace: ...
    def diff_stats(self, worktree_path: str) -> ChangeSet: ...
    def diff_text(self, worktree_path: str) -> str: ...
    def commit_all(self, worktree_path: str, message: str) -> str: ...
    def remove_worktree(self, repo_path: str, worktree_path: str) -> None: ...


class CodingAgentPort(Protocol):
    def execute(self, request: CodingExecutionRequest) -> AsyncIterator[CodingAgentEvent]: ...


class TestRunnerPort(Protocol):
    async def run_tests(self, worktree_path: str) -> TestResult: ...


class OrchestratorPort(Protocol):
    """Implementation process owner (Phase 1: simple planner, Phase 2: Deep Agents)."""

    async def gather_context(self, run: ExecutionRun, spec_markdown: str) -> str:
        """Trả codebase map markdown (ghi thành artifact)."""
        ...

    async def build_plan(self, run: ExecutionRun, spec_markdown: str) -> ExecutionPlan: ...

    def build_coding_prompt(
        self,
        run: ExecutionRun,
        spec_markdown: str,
        plan: ExecutionPlan,
        failure_context: str | None = None,
    ) -> str: ...


class GitHubContextPort(Protocol):
    """Đọc remote context (issue/PR) — external write vẫn qua approval (ADR-008/009)."""

    async def fetch_context(self, url: str) -> str:
        """Trả markdown tóm tắt issue/PR để đưa vào coding context."""
        ...


class FigmaContextPort(Protocol):
    """Figma context agent (conditional) — chỉ đọc design context (PLAN §7.1)."""

    async def fetch_context(self, figma_url: str) -> dict:
        """Trả normalized design context (component/frame/token) dạng dict."""
        ...


class BrowserVerifierPort(Protocol):
    """Browser verification (P14) — ưu tiên Playwright test/CLI trước MCP."""

    def applicable(self, worktree_path: str) -> bool: ...
    async def run(self, worktree_path: str) -> TestResult: ...


class ReviewerPort(Protocol):
    """Reviewer read-only trên diff/worktree, trả structured findings (ADR-012).

    Phase 3 dùng deterministic reviewers; LLM reviewer subagents cắm vào
    cùng port này sau mà không đổi pipeline."""

    @property
    def name(self) -> str: ...

    async def review(self, request: ReviewRequest) -> ReviewResult: ...


class EventPublisherPort(Protocol):
    async def publish(self, event: RunEvent) -> RunEvent:
        """Persist first, publish live second."""
        ...

    def subscribe(self, run_id: str, after_sequence: int = 0) -> AsyncIterator[RunEvent]: ...
