"""Application tests — full run lifecycle với fake ports, không API/model/subprocess."""

from __future__ import annotations

from datetime import UTC, datetime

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


class FakeGit:
    def __init__(self) -> None:
        self.commits: list[str] = []
        self.has_changes = True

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


class FakeCodingAgent:
    def __init__(self) -> None:
        self.sessions = 0

    async def execute(self, request: CodingExecutionRequest):
        self.sessions += 1
        yield CodingAgentEvent("session_started", {"provider": "fake"})
        yield CodingAgentEvent("file_changed", {"path": "app.py"})
        yield CodingAgentEvent("session_completed", {"success": True})


class FakeTestRunner:
    def __init__(self, results: list[bool] | None = None) -> None:
        self.results = results or [True]
        self.calls = 0

    async def run_tests(self, worktree_path: str) -> TestResult:
        passed = self.results[min(self.calls, len(self.results) - 1)]
        self.calls += 1
        return TestResult(
            passed=passed, exit_code=0 if passed else 1, summary="1 failed" if not passed else "ok"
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
):
    runs = InMemoryRuns()
    approvals = InMemoryApprovals()
    bus = FakeBus()
    git = FakeGit()
    test_runner = FakeTestRunner(test_results)
    coding = FakeCodingAgent()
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
    pipeline, runs, _, bus, _, coding, test_runner = make_pipeline(
        test_results=[False, False, False], run=run
    )
    await pipeline.start("run-1")
    saved = runs.get("run-1")
    assert saved.status is RunStatus.BLOCKED
    assert saved.blocked_reason == "verification_failed_repair_budget_exhausted"
    # 1 lần đầu + 2 repair
    assert coding.sessions == 3
    assert test_runner.calls == 3


async def test_repair_recovers_when_tests_pass_second_time() -> None:
    pipeline, runs, approvals, _, _, coding, _ = make_pipeline(test_results=[False, True])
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
