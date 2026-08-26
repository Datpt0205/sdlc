"""Application tests — full run lifecycle với fake ports, không API/model/subprocess."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from agentic_platform.application.dto import (
    CodingAgentEvent,
    CodingExecutionRequest,
    TestResult,
)
from agentic_platform.application.events import EventType, RunEvent
from agentic_platform.application.use_cases.pipeline import RunPipeline
from agentic_platform.domain.approval.approval import ApprovalRequest, ApprovalStatus
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import (
    ExecutionBudget,
    RepositoryLocation,
    RunPhase,
    RunStatus,
    SpecReference,
)
from agentic_platform.domain.planning.plan import ExecutionPlan, PlanItem
from agentic_platform.domain.workspace.workspace import (
    AcceptanceItem,
    ChangeSet,
    ChangeType,
    FileChange,
    Workspace,
)

SPEC_OK = """# Feature
## Acceptance Criteria
- AC-01: does the thing.
"""

SPEC_NO_AC = "# Feature\nNo criteria."


# ── Fakes ────────────────────────────────────────────────────────────


class FakeClock:
    def now(self) -> datetime:
        return datetime(2026, 8, 19, tzinfo=UTC)


class InMemoryRuns:
    def __init__(self) -> None:
        self.data: dict[str, ExecutionRun] = {}

    def add(self, run: ExecutionRun) -> None:
        self.data[run.id] = run

    def get(self, run_id: str) -> ExecutionRun:
        return self.data[run_id]

    def save(self, run: ExecutionRun) -> None:
        self.data[run.id] = run

    def list_all(self):
        return list(self.data.values())


class InMemoryApprovals:
    def __init__(self) -> None:
        self.data: dict[str, ApprovalRequest] = {}

    def add(self, approval: ApprovalRequest) -> None:
        self.data[approval.id] = approval

    def get(self, approval_id: str) -> ApprovalRequest:
        return self.data[approval_id]

    def save(self, approval: ApprovalRequest) -> None:
        self.data[approval.id] = approval

    def list_for_run(self, run_id: str):
        return [a for a in self.data.values() if a.run_id == run_id]


class InMemoryAcceptance:
    def __init__(self) -> None:
        self.items: list[AcceptanceItem] = []

    def replace_for_run(self, run_id: str, items) -> None:
        self.items = list(items)

    def list_for_run(self, run_id: str):
        return self.items

    def update_statuses(self, run_id: str, **kwargs) -> None:
        pass


class FakeWorkspace:
    def __init__(self, spec_markdown: str) -> None:
        self.spec_markdown = spec_markdown

    def ingest_spec(self, run_id: str, spec_path: str) -> SpecReference:
        return SpecReference(spec_path, f"/data/{run_id}/spec.md", "hash")

    def read_spec(self, run_id: str) -> str:
        return self.spec_markdown

    def write_artifact(self, run_id: str, relative_path: str, content: str) -> str:
        return f"/data/{run_id}/{relative_path}"

    def copy_artifact(self, run_id: str, relative_path: str, source_path: str) -> str:
        return f"/data/{run_id}/{relative_path}"

    def write_archive(self, relative_path: str, content: str) -> str:
        return f"/data/archive/{relative_path}"


class FakeGit:
    def __init__(self, remote: str | None = "https://github.com/o/r.git") -> None:
        self.commits: list[str] = []
        self.has_changes = True
        self.remote = remote
        self.pushes: list[tuple[str, str]] = []

    def validate_repository(self, path: str, base_branch: str) -> None:
        pass

    def create_worktree(self, repo_path: str, base_branch: str, run_id: str):
        return Workspace(run_id, repo_path, f"/wt/{run_id}", f"agent/{run_id}", base_branch)

    def diff_stats(self, worktree_path: str) -> ChangeSet:
        if not self.has_changes:
            return ChangeSet()
        return ChangeSet(
            files=(FileChange("app.py", ChangeType.MODIFIED),), additions=5, deletions=1
        )

    def diff_text(self, worktree_path: str) -> str:
        return "diff --git ..."

    def commit_all(self, worktree_path: str, message: str) -> str:
        self.commits.append(message)
        return "abc1234"

    def remove_worktree(self, repo_path: str, worktree_path: str) -> None:
        pass

    def remote_url(self, worktree_path: str, remote: str = "origin") -> str | None:
        return self.remote

    def push_branch(self, worktree_path: str, branch: str, remote: str = "origin") -> None:
        self.pushes.append((remote, branch))


class InMemoryArtifacts:
    def __init__(self) -> None:
        self.items: list = []

    def add(self, artifact):
        self.items.append(artifact)
        return artifact

    def list_for_run(self, run_id: str):
        return [a for a in self.items if a.run_id == run_id]

    def kinds(self) -> list[str]:
        return [a.kind for a in self.items]


class InMemoryCodingSessions:
    def __init__(self) -> None:
        self.items: list = []

    def start(self, session):
        import dataclasses

        stored = dataclasses.replace(session, id=len(self.items) + 1)
        self.items.append(stored)
        return stored

    def finish(self, session) -> None:
        self.items = [session if s.id == session.id else s for s in self.items]

    def list_for_run(self, run_id: str):
        return [s for s in self.items if s.run_id == run_id]


class FakeGitHubWrite:
    def __init__(self, url: str = "https://github.com/o/r/pull/1") -> None:
        self.url = url
        self.requests: list = []
        self.boom: Exception | None = None

    async def create_pull_request(self, request) -> str:
        if self.boom:
            raise self.boom
        self.requests.append(request)
        return self.url


class FakeCodingAgent:
    def __init__(self) -> None:
        self.sessions = 0

    async def execute(self, request: CodingExecutionRequest):
        self.sessions += 1
        yield CodingAgentEvent("session_started", {"provider": "fake"})
        yield CodingAgentEvent("file_changed", {"path": "app.py"})
        yield CodingAgentEvent("session_completed", {"success": True})


class FakeTestRunner:
    def __init__(self, results: list[bool] | None = None, environment_error: bool = False) -> None:
        self.results = results or [True]
        self.environment_error = environment_error
        self.calls = 0
        self.commands: list[tuple[str, str]] = []

    async def run_tests(
        self, worktree_path: str, repository_path: str = "", command: str = ""
    ) -> TestResult:
        self.commands.append((repository_path, command))
        passed = self.results[min(self.calls, len(self.results) - 1)]
        self.calls += 1
        return TestResult(
            passed=passed,
            exit_code=0 if passed else (2 if self.environment_error else 1),
            summary="1 failed" if not passed else "ok",
            environment_error=self.environment_error and not passed,
        )


class FakeOrchestrator:
    async def gather_context(self, run, spec_markdown: str) -> str:
        return "# map"

    async def build_plan(self, run, spec_markdown: str) -> ExecutionPlan:
        return ExecutionPlan(
            run_id=run.id,
            items=[PlanItem(id="T-01", title="implement", acceptance_refs=("AC-01",))],
        )

    def build_coding_prompt(self, run, spec_markdown, plan, failure_context=None) -> str:
        return "do it"


class FakeBus:
    def __init__(self) -> None:
        self.events: list[RunEvent] = []
        self._seq = 0

    async def publish(self, event: RunEvent) -> RunEvent:
        self._seq += 1
        self.events.append(event)
        return event

    def subscribe(self, run_id: str, after_sequence: int = 0):
        raise NotImplementedError

    def types(self) -> list[str]:
        return [e.type for e in self.events]


# ── Harness ──────────────────────────────────────────────────────────


def make_run(**kwargs) -> ExecutionRun:
    defaults = dict(
        id="run-1",
        repository=RepositoryLocation("C:/repo", "main"),
        spec=SpecReference("C:/spec.md", "/data/run-1/spec.md", "hash"),
    )
    defaults.update(kwargs)
    return ExecutionRun(**defaults)


class FakeBlockReviewer:
    """Reviewer luôn BLOCK — mô phỏng finding nghiêm trọng."""

    name = "fake-blocker"

    def __init__(self) -> None:
        self.calls = 0

    async def review(self, request):
        from agentic_platform.application.dto import ReviewFinding, ReviewResult

        self.calls += 1
        return ReviewResult(
            reviewer=self.name,
            status="block",
            summary="always block",
            findings=(ReviewFinding(severity="critical", title="fake finding"),),
        )


def make_pipeline(
    spec: str = SPEC_OK,
    test_results: list[bool] | None = None,
    run: ExecutionRun | None = None,
    reviewers: list | None = None,
    git: FakeGit | None = None,
    github_write=None,
    coding=None,
    artifacts=None,
    coding_sessions=None,
):
    runs = InMemoryRuns()
    approvals = InMemoryApprovals()
    bus = FakeBus()
    git = git or FakeGit()
    test_runner = FakeTestRunner(test_results)
    coding = coding or FakeCodingAgent()
    run = run or make_run()
    runs.add(run)
    pipeline = RunPipeline(
        runs=runs,
        approvals=approvals,
        acceptance=InMemoryAcceptance(),
        workspace=FakeWorkspace(spec),
        git=git,
        orchestrator=FakeOrchestrator(),
        coding_agent=coding,
        test_runner=test_runner,
        events=bus,
        clock=FakeClock(),
        reviewers=reviewers or [],
        github_write=github_write,
        artifacts=artifacts,
        coding_sessions=coding_sessions,
    )
    return pipeline, runs, approvals, bus, git, coding, test_runner


# ── Tests ────────────────────────────────────────────────────────────


async def test_happy_path_reaches_awaiting_approval() -> None:
    pipeline, runs, approvals, bus, git, coding, _ = make_pipeline()
    await pipeline.start("run-1")
    run = runs.get("run-1")
    assert run.phase is RunPhase.AWAITING_APPROVAL
    assert run.verification_passed
    assert coding.sessions == 1
    assert len(approvals.list_for_run("run-1")) == 1
    assert EventType.APPROVAL_REQUESTED in bus.types()
    assert EventType.GIT_WORKTREE_CREATED in bus.types()


async def test_approve_commits_and_completes() -> None:
    pipeline, runs, approvals, bus, git, _, _ = make_pipeline()
    await pipeline.start("run-1")
    approval = approvals.list_for_run("run-1")[0]
    await pipeline.approve("run-1", approval.id, None)
    run = runs.get("run-1")
    assert run.phase is RunPhase.COMPLETED
    assert run.commit_sha == "abc1234"
    assert git.commits, "commit phải được tạo"
    assert EventType.RUN_COMPLETED in bus.types()


async def test_spec_without_acceptance_blocks_run() -> None:
    pipeline, runs, _, bus, _, coding, _ = make_pipeline(spec=SPEC_NO_AC)
    await pipeline.start("run-1")
    run = runs.get("run-1")
    assert run.status is RunStatus.BLOCKED
    assert run.blocked_reason == "input_not_implementation_ready"
    assert coding.sessions == 0, "không được coding khi input chưa ready"
    assert EventType.RUN_BLOCKED in bus.types()


async def test_test_failure_triggers_bounded_repair_then_blocked() -> None:
    run = make_run(budget=ExecutionBudget(max_repair_loops=2))
    # [0] = baseline xanh, sau đó 3 lượt verify đỏ
    pipeline, runs, _, bus, _, coding, test_runner = make_pipeline(
        test_results=[True, False, False, False], run=run
    )
    await pipeline.start("run-1")
    saved = runs.get("run-1")
    assert saved.status is RunStatus.BLOCKED
    assert saved.blocked_reason == "verification_failed_repair_budget_exhausted"
    # 1 lần đầu + 2 repair
    assert coding.sessions == 3
    assert test_runner.calls == 4  # 1 baseline + 3 verify


async def test_repair_recovers_when_tests_pass_second_time() -> None:
    pipeline, runs, approvals, _, _, coding, _ = make_pipeline(
        test_results=[True, False, True]  # baseline xanh → verify đỏ → repair xanh
    )
    await pipeline.start("run-1")
    run = runs.get("run-1")
    assert run.phase is RunPhase.AWAITING_APPROVAL
    assert coding.sessions == 2
    assert run.repair_loops_used == 1


async def test_reject_then_repair_produces_new_approval() -> None:
    pipeline, runs, approvals, bus, _, coding, _ = make_pipeline()
    await pipeline.start("run-1")
    first = approvals.list_for_run("run-1")[0]
    await pipeline.reject("run-1", first.id, "sai naming")
    assert approvals.get(first.id).status is ApprovalStatus.REJECTED
    await pipeline.continue_after_rejection("run-1", "sai naming")
    run = runs.get("run-1")
    assert run.phase is RunPhase.AWAITING_APPROVAL
    assert coding.sessions == 2
    assert len(approvals.list_for_run("run-1")) == 2
    assert EventType.APPROVAL_REJECTED in bus.types()


async def test_review_block_triggers_bounded_repair_then_blocked() -> None:
    """Phase 3: BLOCK finding → repair task → hết budget → BLOCKED (không loop vô hạn)."""
    run = make_run(budget=ExecutionBudget(max_repair_loops=2))
    blocker = FakeBlockReviewer()
    pipeline, runs, approvals, bus, _, coding, _ = make_pipeline(run=run, reviewers=[blocker])
    await pipeline.start("run-1")
    saved = runs.get("run-1")
    assert saved.status is RunStatus.BLOCKED
    assert saved.blocked_reason == "review_block_repair_budget_exhausted"
    assert coding.sessions == 3  # 1 lần đầu + 2 repair
    assert blocker.calls == 3
    assert not approvals.list_for_run("run-1"), "BLOCK thì không được xin approval"
    assert EventType.REVIEW_COMPLETED in bus.types()


async def test_review_warning_does_not_block_approval() -> None:
    class WarnReviewer:
        name = "warner"

        async def review(self, request):
            from agentic_platform.application.dto import ReviewResult

            return ReviewResult(reviewer=self.name, status="warning", summary="minor")

    pipeline, runs, approvals, _, _, coding, _ = make_pipeline(reviewers=[WarnReviewer()])
    await pipeline.start("run-1")
    assert runs.get("run-1").phase is RunPhase.AWAITING_APPROVAL
    assert coding.sessions == 1
    assert len(approvals.list_for_run("run-1")) == 1


async def test_github_context_failure_is_warning_not_fatal() -> None:
    """P12: context ngoài là optional — fetch lỗi thì warn, run vẫn chạy tiếp."""
    from agentic_platform.domain.execution.values import RunContext

    class BoomGitHub:
        async def fetch_context(self, url: str) -> str:
            raise RuntimeError("network down")

    run = make_run(context=RunContext(github_context_url="https://github.com/o/r/issues/1"))
    runs = InMemoryRuns()
    runs.add(run)
    bus = FakeBus()
    pipeline = RunPipeline(
        runs=runs,
        approvals=InMemoryApprovals(),
        acceptance=InMemoryAcceptance(),
        workspace=FakeWorkspace(SPEC_OK),
        git=FakeGit(),
        orchestrator=FakeOrchestrator(),
        coding_agent=FakeCodingAgent(),
        test_runner=FakeTestRunner(),
        events=bus,
        clock=FakeClock(),
        github_context=BoomGitHub(),
    )
    await pipeline.start("run-1")
    assert runs.get("run-1").phase is RunPhase.AWAITING_APPROVAL
    assert EventType.MCP_TOOL_FAILED in bus.types()


async def test_browser_verification_failure_triggers_repair() -> None:
    """P14: unit tests xanh nhưng browser tests đỏ → coi như verify fail."""

    class FailingBrowser:
        def applicable(self, worktree_path: str) -> bool:
            return True

        async def run(self, worktree_path: str) -> TestResult:
            return TestResult(passed=False, exit_code=1, summary="browser: 1 failed")

    run = make_run(budget=ExecutionBudget(max_repair_loops=1))
    runs = InMemoryRuns()
    runs.add(run)
    bus = FakeBus()
    coding = FakeCodingAgent()
    pipeline = RunPipeline(
        runs=runs,
        approvals=InMemoryApprovals(),
        acceptance=InMemoryAcceptance(),
        workspace=FakeWorkspace(SPEC_OK),
        git=FakeGit(),
        orchestrator=FakeOrchestrator(),
        coding_agent=coding,
        test_runner=FakeTestRunner(),
        events=bus,
        clock=FakeClock(),
        browser_verifier=FailingBrowser(),
    )
    await pipeline.start("run-1")
    saved = runs.get("run-1")
    assert saved.status is RunStatus.BLOCKED
    assert coding.sessions == 2  # 1 + 1 repair
    browser_events = [
        e
        for e in bus.events
        if e.type == EventType.TEST_FAILED and e.payload.get("kind") == "browser"
    ]
    assert browser_events, "phải có test.failed kind=browser"


async def test_auto_commit_when_approval_not_required() -> None:
    from agentic_platform.domain.execution.values import RunOptions

    run = make_run(options=RunOptions(require_commit_approval=False))
    pipeline, runs, approvals, _, git, _, _ = make_pipeline(run=run)
    await pipeline.start("run-1")
    assert runs.get("run-1").phase is RunPhase.COMPLETED
    assert not approvals.list_for_run("run-1")
    assert git.commits


# ── External write: push + create PR sau approval (ADR-008) ──────────


async def test_approve_pushes_and_creates_pr_when_github_write_allowed() -> None:
    from agentic_platform.domain.execution.values import RunOptions

    run = make_run(options=RunOptions(allow_github_write=True))
    hub = FakeGitHubWrite()
    pipeline, runs, approvals, bus, git, _, _ = make_pipeline(run=run, github_write=hub)
    await pipeline.start("run-1")

    approval = approvals.list_for_run("run-1")[0]
    assert approval.action.value == "CREATE_PR", "external write phải xin đúng loại approval"
    assert approval.request_payload["create_pr"] is True

    await pipeline.approve("run-1", approval.id, None)
    saved = runs.get("run-1")
    assert saved.phase is RunPhase.COMPLETED
    assert saved.commit_sha == "abc1234"
    assert git.pushes == [("origin", saved.branch_name)]
    assert saved.pull_request_url == "https://github.com/o/r/pull/1"
    assert EventType.GIT_PUSH_COMPLETED in bus.types()
    assert EventType.GITHUB_PR_CREATED in bus.types()
    body = hub.requests[0].body
    assert "AC-01" in body, "PR body phải mang evidence acceptance"


async def test_no_push_when_github_write_not_allowed() -> None:
    hub = FakeGitHubWrite()
    pipeline, runs, approvals, bus, git, _, _ = make_pipeline(github_write=hub)
    approval_action = None
    await pipeline.start("run-1")
    approval = approvals.list_for_run("run-1")[0]
    approval_action = approval.action.value
    await pipeline.approve("run-1", approval.id, None)
    assert approval_action == "COMMIT"
    assert git.pushes == []
    assert hub.requests == []
    assert runs.get("run-1").pull_request_url is None


async def test_external_write_requires_approval_even_when_commit_approval_off() -> None:
    """Fail closed: tắt commit approval KHÔNG được phép bỏ qua gate cho push/PR."""
    from agentic_platform.domain.execution.values import RunOptions

    run = make_run(options=RunOptions(require_commit_approval=False, allow_github_write=True))
    pipeline, runs, approvals, _, git, _, _ = make_pipeline(run=run, github_write=FakeGitHubWrite())
    await pipeline.start("run-1")
    assert runs.get("run-1").phase is RunPhase.AWAITING_APPROVAL
    assert len(approvals.list_for_run("run-1")) == 1
    assert git.pushes == [], "chưa duyệt thì không được push"


async def test_missing_remote_fails_run_after_commit() -> None:
    from agentic_platform.domain.execution.values import RunOptions

    run = make_run(options=RunOptions(allow_github_write=True))
    pipeline, runs, approvals, bus, git, _, _ = make_pipeline(
        run=run, git=FakeGit(remote=None), github_write=FakeGitHubWrite()
    )
    await pipeline.start("run-1")
    approval = approvals.list_for_run("run-1")[0]
    await pipeline.approve("run-1", approval.id, None)
    saved = runs.get("run-1")
    assert saved.status is RunStatus.FAILED
    assert saved.error_code == "EXTERNAL_WRITE_FAILED"
    assert saved.commit_sha == "abc1234", "commit đã thành công thì phải giữ lại"


async def test_pr_api_failure_fails_run_loudly() -> None:
    from agentic_platform.application.errors import ApplicationError
    from agentic_platform.domain.execution.values import RunOptions

    run = make_run(options=RunOptions(allow_github_write=True))
    hub = FakeGitHubWrite()
    hub.boom = ApplicationError("GitHub 403 — token thiếu quyền")
    pipeline, runs, approvals, bus, git, _, _ = make_pipeline(run=run, github_write=hub)
    await pipeline.start("run-1")
    approval = approvals.list_for_run("run-1")[0]
    await pipeline.approve("run-1", approval.id, None)
    saved = runs.get("run-1")
    assert saved.status is RunStatus.FAILED
    assert saved.error_code == "EXTERNAL_WRITE_FAILED"
    assert saved.pushed is True, "push xong mới hỏng ở bước PR"
    assert EventType.ERROR_RAISED in bus.types()


# ── Budget cứng (PLAN.md §37) ────────────────────────────────────────


async def test_runtime_budget_stops_run(monkeypatch) -> None:
    """max_runtime_minutes phải thật sự dừng run, không chỉ nằm trong config."""
    import asyncio

    from agentic_platform.application.use_cases import pipeline as pipeline_module

    class SlowCodingAgent:
        sessions = 0

        async def execute(self, request):
            await asyncio.sleep(5)
            yield CodingAgentEvent("session_completed", {"success": True})

    monkeypatch.setattr(pipeline_module, "_runtime_budget_seconds", lambda run: 0.05)
    pipeline, runs, approvals, bus, _, _, _ = make_pipeline(coding=SlowCodingAgent())
    await pipeline.start("run-1")
    saved = runs.get("run-1")
    assert saved.status is RunStatus.FAILED
    assert saved.error_code == "BUDGET_EXCEEDED"
    assert EventType.BUDGET_EXCEEDED in bus.types()
    assert not approvals.list_for_run("run-1")


async def test_subagent_budget_stops_run() -> None:
    class FanOutCodingAgent:
        async def execute(self, request):
            yield CodingAgentEvent("session_started", {"provider": "fake"})
            for i in range(5):
                yield CodingAgentEvent("subagent_started", {"description": f"sub-{i}"})
            yield CodingAgentEvent("session_completed", {"success": True})

    run = make_run(budget=ExecutionBudget(max_subagents=2))
    pipeline, runs, _, bus, _, _, _ = make_pipeline(run=run, coding=FanOutCodingAgent())
    await pipeline.start("run-1")
    saved = runs.get("run-1")
    assert saved.status is RunStatus.FAILED
    assert saved.error_code == "BUDGET_EXCEEDED"
    assert saved.subagents_used == 3, "dừng ngay ở subagent vượt ngưỡng"
    assert EventType.BUDGET_EXCEEDED in bus.types()


async def test_model_cost_budget_stops_run() -> None:
    class CostlyCodingAgent:
        async def execute(self, request):
            yield CodingAgentEvent("session_started", {"provider": "fake"})
            yield CodingAgentEvent(
                "usage", {"input_tokens": 10, "output_tokens": 20, "turns": 3, "cost_usd": 5.0}
            )
            yield CodingAgentEvent("session_completed", {"success": True})

    run = make_run(budget=ExecutionBudget(max_model_budget_usd=1.0))
    pipeline, runs, _, bus, _, _, _ = make_pipeline(run=run, coding=CostlyCodingAgent())
    await pipeline.start("run-1")
    saved = runs.get("run-1")
    assert saved.status is RunStatus.FAILED
    assert saved.error_code == "BUDGET_EXCEEDED"
    assert EventType.BUDGET_EXCEEDED in bus.types()


async def test_model_cost_under_budget_completes() -> None:
    class CheapCodingAgent:
        async def execute(self, request):
            yield CodingAgentEvent("session_started", {"provider": "fake"})
            yield CodingAgentEvent("usage", {"turns": 2, "cost_usd": 0.01})
            yield CodingAgentEvent("session_completed", {"success": True})

    run = make_run(budget=ExecutionBudget(max_model_budget_usd=1.0))
    pipeline, runs, _, _, _, _, _ = make_pipeline(run=run, coding=CheapCodingAgent())
    await pipeline.start("run-1")
    assert runs.get("run-1").phase is RunPhase.AWAITING_APPROVAL


# ── Artifacts + coding sessions được index (PLAN.md §18.1) ───────────


async def test_artifacts_are_indexed() -> None:
    artifacts = InMemoryArtifacts()
    pipeline, _, _, _, _, _, _ = make_pipeline(artifacts=artifacts)
    await pipeline.start("run-1")
    kinds = artifacts.kinds()
    assert "codebase_map" in kinds
    assert "review_findings" in kinds
    assert all(a.relative_path for a in artifacts.items)


async def test_coding_session_recorded_with_usage() -> None:
    class UsageCodingAgent:
        async def execute(self, request):
            yield CodingAgentEvent("session_started", {"provider": "fake"})
            yield CodingAgentEvent(
                "usage",
                {"input_tokens": 100, "output_tokens": 40, "turns": 7, "cost_usd": 0.25},
            )
            yield CodingAgentEvent("session_completed", {"success": True})

    sessions = InMemoryCodingSessions()
    pipeline, _, _, _, _, _, _ = make_pipeline(coding=UsageCodingAgent(), coding_sessions=sessions)
    await pipeline.start("run-1")
    records = sessions.list_for_run("run-1")
    assert len(records) == 1
    assert records[0].turns == 7
    assert records[0].input_tokens == 100
    assert records[0].cost_usd == 0.25
    assert records[0].success is True


# ── Capability bundle: skill/subagent/MCP chọn trên UI → coding session ──


class FakeCatalog:
    """Catalog giả — ghi lại lời gọi, trả bundle ngoài worktree."""

    def __init__(self) -> None:
        self.selections: list = []

    def list_all(self):
        return []

    def validate(self, selection) -> None:
        pass

    def build_bundle(self, run_id: str, selection):
        from agentic_platform.application.dto import CapabilityBundle

        self.selections.append(selection)
        return CapabilityBundle(
            plugin_dir=f"/data/runs/{run_id}/capabilities/plugin",
            mcp_config_path=f"/data/runs/{run_id}/capabilities/mcp-config.json",
            skills=selection.skills,
            agents=selection.agents,
            mcp_servers=selection.mcp_servers,
            missing_env=("GITHUB_TOKEN",) if selection.mcp_servers else (),
        )


class CapturingCodingAgent(FakeCodingAgent):
    def __init__(self) -> None:
        super().__init__()
        self.requests: list = []

    async def execute(self, request: CodingExecutionRequest):
        self.requests.append(request)
        async for ev in super().execute(request):
            yield ev


def _run_with_capabilities(**kwargs):
    from agentic_platform.domain.execution.values import RunCapabilities, RunContext

    return make_run(context=RunContext(capabilities=RunCapabilities(**kwargs)))


async def test_selected_capabilities_reach_coding_session() -> None:
    catalog = FakeCatalog()
    coding = CapturingCodingAgent()
    run = _run_with_capabilities(skills=("verify-change",), mcp_servers=("github",))
    runs = InMemoryRuns()
    runs.add(run)
    bus = FakeBus()
    pipeline = RunPipeline(
        runs=runs,
        approvals=InMemoryApprovals(),
        acceptance=InMemoryAcceptance(),
        workspace=FakeWorkspace(SPEC_OK),
        git=FakeGit(),
        orchestrator=FakeOrchestrator(),
        coding_agent=coding,
        test_runner=FakeTestRunner(),
        events=bus,
        clock=FakeClock(),
        capabilities=catalog,
    )
    await pipeline.start("run-1")

    assert catalog.selections, "phải hỏi catalog dựng bundle"
    assert catalog.selections[0].skills == ("verify-change",)
    request = coding.requests[0]
    assert request.plugin_dir == "/data/runs/run-1/capabilities/plugin"
    assert request.mcp_config_path == "/data/runs/run-1/capabilities/mcp-config.json"
    assert "worktree" not in (request.plugin_dir or ""), "bundle không được nằm trong worktree"

    attached = [e for e in bus.events if e.type == EventType.CAPABILITIES_ATTACHED]
    assert len(attached) == 1
    assert attached[0].payload["skills"] == ["verify-change"]
    assert attached[0].payload["missing_env"] == ["GITHUB_TOKEN"]


async def test_no_capabilities_selected_means_no_flags_and_no_event() -> None:
    catalog = FakeCatalog()
    coding = CapturingCodingAgent()
    runs = InMemoryRuns()
    runs.add(make_run())
    bus = FakeBus()
    pipeline = RunPipeline(
        runs=runs,
        approvals=InMemoryApprovals(),
        acceptance=InMemoryAcceptance(),
        workspace=FakeWorkspace(SPEC_OK),
        git=FakeGit(),
        orchestrator=FakeOrchestrator(),
        coding_agent=coding,
        test_runner=FakeTestRunner(),
        events=bus,
        clock=FakeClock(),
        capabilities=catalog,
    )
    await pipeline.start("run-1")
    assert catalog.selections == []
    assert coding.requests[0].plugin_dir is None
    assert EventType.CAPABILITIES_ATTACHED not in bus.types()


async def test_create_run_rejects_capability_outside_catalog() -> None:
    from agentic_platform.application.dto import CreateRunInput
    from agentic_platform.application.errors import InvalidInputError
    from agentic_platform.application.use_cases.create_run import CreateRunUseCase

    class StrictCatalog(FakeCatalog):
        def validate(self, selection) -> None:
            raise InvalidInputError("Capability không có trong catalog: skill:../evil")

    use_case = CreateRunUseCase(
        runs=InMemoryRuns(),
        git=FakeGit(),
        workspace=FakeWorkspace(SPEC_OK),
        events=FakeBus(),
        clock=FakeClock(),
        capabilities=StrictCatalog(),
    )
    import os
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        spec = os.path.join(tmp, "spec.md")
        with open(spec, "w", encoding="utf-8") as handle:
            handle.write(SPEC_OK)
        with pytest.raises(InvalidInputError):
            await use_case.execute(
                CreateRunInput(
                    repository_path=tmp,
                    base_branch="main",
                    spec_path=spec,
                    skills=("../evil",),
                )
            )


# ── Lỗi môi trường test ≠ lỗi code của agent ─────────────────────────


async def test_environment_error_blocks_without_burning_repair_budget() -> None:
    """pytest collection error (exit 2) là môi trường hỏng — agent sửa code không
    cứu được, nên phải BLOCKED ngay thay vì đốt repair loop."""
    run = make_run(budget=ExecutionBudget(max_repair_loops=2))
    runs = InMemoryRuns()
    runs.add(run)
    bus = FakeBus()
    coding = FakeCodingAgent()
    pipeline = RunPipeline(
        runs=runs,
        approvals=InMemoryApprovals(),
        acceptance=InMemoryAcceptance(),
        workspace=FakeWorkspace(SPEC_OK),
        git=FakeGit(),
        orchestrator=FakeOrchestrator(),
        coding_agent=coding,
        # baseline xanh, rồi môi trường hỏng giữa chừng
        test_runner=FakeTestRunner(results=[True, False], environment_error=True),
        events=bus,
        clock=FakeClock(),
    )
    await pipeline.start("run-1")

    saved = runs.get("run-1")
    assert saved.status is RunStatus.BLOCKED
    assert saved.blocked_reason == "test_environment_error"
    assert saved.repair_loops_used == 0, "không được tiêu repair budget cho lỗi môi trường"
    assert coding.sessions == 1, "không được gọi lại agent"
    blocked = [e for e in bus.events if e.type == EventType.RUN_BLOCKED][0]
    assert "Lệnh chạy test" in blocked.payload["hint"]


async def test_test_command_and_repo_path_reach_runner() -> None:
    from agentic_platform.domain.execution.values import RunOptions

    run = make_run(options=RunOptions(test_command="uv run pytest -q"))
    pipeline, runs, _, _, _, _, runner = make_pipeline(run=run)
    await pipeline.start("run-1")

    repo_path, command = runner.commands[0]
    assert command == "uv run pytest -q"
    assert repo_path == "C:/repo", "runner cần repo path để dò venv của dự án"


async def test_broken_baseline_blocks_before_spending_on_model() -> None:
    """Suite đỏ sẵn ⇒ chặn TRƯỚC khi gọi agent, không tốn tiền model."""
    runs = InMemoryRuns()
    runs.add(make_run())
    bus = FakeBus()
    coding = FakeCodingAgent()
    pipeline = RunPipeline(
        runs=runs,
        approvals=InMemoryApprovals(),
        acceptance=InMemoryAcceptance(),
        workspace=FakeWorkspace(SPEC_OK),
        git=FakeGit(),
        orchestrator=FakeOrchestrator(),
        coding_agent=coding,
        test_runner=FakeTestRunner(results=[False]),
        events=bus,
        clock=FakeClock(),
    )
    await pipeline.start("run-1")

    saved = runs.get("run-1")
    assert saved.status is RunStatus.BLOCKED
    assert saved.blocked_reason == "baseline_tests_failing"
    assert coding.sessions == 0, "không được gọi agent khi môi trường đã đỏ"
    assert saved.repair_loops_used == 0
    baseline = [
        e
        for e in bus.events
        if e.type == EventType.TEST_FAILED and e.payload.get("kind") == "baseline"
    ]
    assert baseline, "phải có event test baseline để cockpit hiển thị"


async def test_green_baseline_lets_run_continue() -> None:
    pipeline, runs, approvals, _, _, coding, runner = make_pipeline()
    await pipeline.start("run-1")

    assert runs.get("run-1").phase is RunPhase.AWAITING_APPROVAL
    assert coding.sessions == 1
    assert runner.calls == 2, "1 baseline + 1 verify"
