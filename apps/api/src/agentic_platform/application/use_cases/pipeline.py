"""RunPipeline — application service điều phối toàn bộ lifecycle một run.

Main sequence (PLAN.md §25): preflight → validate input → context → plan →
worktree → coding → verify (bounded repair loop) → review → approval gate →
commit → completed. Mọi bước emit RunEvent (persist-first) để cockpit
reconstruct realtime; resume dựa trên persisted state, không dựa LLM memory.
"""

from __future__ import annotations

import logging

from agentic_platform.application.dto import CodingExecutionRequest, TestResult
from agentic_platform.application.errors import (
    ApplicationError,
    ConflictError,
    GitError,
    NotFoundError,
)
from agentic_platform.application.events import (
    ActorType,
    EventSource,
    EventType,
    RunEvent,
)
from agentic_platform.application.ports import (
    AcceptanceRepository,
    ApprovalRepository,
    ClockPort,
    CodingAgentPort,
    EventPublisherPort,
    GitPort,
    OrchestratorPort,
    RunRepository,
    TestRunnerPort,
    WorkspacePort,
)
from agentic_platform.application.spec.parser import parse_spec
from agentic_platform.domain.approval.approval import (
    ApprovalAction,
    ApprovalRequest,
)
from agentic_platform.domain.execution.errors import (
    ExecutionDomainError,
    RepairBudgetExceededError,
)
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import RunPhase
from agentic_platform.domain.planning.plan import ExecutionPlan
from agentic_platform.domain.workspace.workspace import AcceptanceItem

logger = logging.getLogger(__name__)

_CODING_EVENT_TYPES = {
    "session_started": EventType.CODING_SESSION_STARTED,
    "message": EventType.CODING_MESSAGE,
    "tool_started": EventType.CODING_TOOL_STARTED,
    "tool_completed": EventType.CODING_TOOL_COMPLETED,
    "subagent_started": EventType.CODING_SUBAGENT_STARTED,
    "subagent_completed": EventType.CODING_SUBAGENT_COMPLETED,
    "retry": EventType.CODING_RETRY,
    "usage": EventType.CODING_USAGE,
    "session_completed": EventType.CODING_SESSION_COMPLETED,
    "file_changed": EventType.FILESYSTEM_CHANGED,
}


class RunPipeline:
    def __init__(
        self,
        runs: RunRepository,
        approvals: ApprovalRepository,
        acceptance: AcceptanceRepository,
        workspace: WorkspacePort,
        git: GitPort,
        orchestrator: OrchestratorPort,
        coding_agent: CodingAgentPort,
        test_runner: TestRunnerPort,
        events: EventPublisherPort,
        clock: ClockPort,
    ) -> None:
        self._runs = runs
        self._approvals = approvals
        self._acceptance = acceptance
        self._workspace = workspace
        self._git = git
        self._orchestrator = orchestrator
        self._coding_agent = coding_agent
        self._test_runner = test_runner
        self._events = events
        self._clock = clock

    # ── public entrypoints ───────────────────────────────────────────

    async def start(self, run_id: str) -> None:
        """Chạy pipeline từ CREATED đến AWAITING_APPROVAL/terminal/BLOCKED."""
        run = self._runs.get(run_id)
        try:
            await self._emit(run, EventType.RUN_STARTED, {})
            await self._set_phase(run, RunPhase.PREFLIGHT)
            self._git.validate_repository(run.repository.path, run.repository.base_branch)

            spec_doc = await self._validate_input(run)
            if spec_doc is None:
                return  # BLOCKED

            await self._set_phase(run, RunPhase.INPUT_READY)
            plan = await self._gather_and_plan(run, spec_doc.markdown)
            await self._ensure_worktree(run)
            await self._coding_loop(run, spec_doc.markdown, plan)
        except ExecutionDomainError as exc:
            await self._fail(run, "INTERNAL", str(exc))
        except GitError as exc:
            await self._fail(run, "WORKTREE_ERROR", str(exc))
        except ApplicationError as exc:
            await self._fail(run, exc.code, str(exc))
        except Exception as exc:  # noqa: BLE001 — pipeline không được chết im lặng
            logger.exception("Run %s crashed", run_id)
            await self._fail(run, "INTERNAL", str(exc))

    async def resume(self, run_id: str) -> None:
        """Resume một run BLOCKED sau khi human bổ sung input."""
        run = self._runs.get(run_id)
        if run.phase is not RunPhase.BLOCKED:
            raise ConflictError(f"Run {run_id} không ở trạng thái BLOCKED")
        try:
            spec_doc = await self._validate_input(run, from_blocked=True)
            if spec_doc is None:
                return
            await self._set_phase(run, RunPhase.INPUT_READY)
            plan = await self._gather_and_plan(run, spec_doc.markdown)
            await self._ensure_worktree(run)
            await self._coding_loop(run, spec_doc.markdown, plan)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Run %s resume crashed", run_id)
            await self._fail(run, "INTERNAL", str(exc))

    async def approve(self, run_id: str, approval_id: str, feedback: str | None) -> ApprovalRequest:
        run, approval = self._load_approval(run_id, approval_id)
        approval.approve(self._clock.now(), feedback)
        self._approvals.save(approval)
        await self._emit(
            run,
            EventType.APPROVAL_APPROVED,
            {"approval_id": approval.id, "feedback": feedback},
            actor_type=ActorType.HUMAN,
            actor_id="user",
        )
        run.grant_approval()
        await self._commit_flow(run)
        return approval

    async def reject(self, run_id: str, approval_id: str, feedback: str | None) -> ApprovalRequest:
        """Chỉ ghi nhận rejection; repair loop chạy qua continue_after_rejection."""
        run, approval = self._load_approval(run_id, approval_id)
        approval.reject(self._clock.now(), feedback)
        self._approvals.save(approval)
        await self._emit(
            run,
            EventType.APPROVAL_REJECTED,
            {"approval_id": approval.id, "feedback": feedback},
            actor_type=ActorType.HUMAN,
            actor_id="user",
        )
        return approval

    async def continue_after_rejection(self, run_id: str, feedback: str | None) -> None:
        run = self._runs.get(run_id)
        try:
            await self._repair_after_rejection(run, feedback)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Run %s repair-after-rejection crashed", run_id)
            await self._fail(run, "INTERNAL", str(exc))

    def _load_approval(self, run_id: str, approval_id: str) -> tuple[ExecutionRun, ApprovalRequest]:
        run = self._runs.get(run_id)
        approval = self._approvals.get(approval_id)
        if approval.run_id != run.id:
            raise NotFoundError("Approval không thuộc run này")
        return run, approval

    async def cancel(self, run_id: str) -> None:
        run = self._runs.get(run_id)
        run.cancel(self._clock.now())
        self._runs.save(run)
        await self._emit(run, EventType.RUN_CANCELLED, {"phase": run.phase.value})

    # ── pipeline stages ──────────────────────────────────────────────

    async def _validate_input(self, run: ExecutionRun, from_blocked: bool = False):
        if from_blocked:
            run.transition_to(RunPhase.INPUT_VALIDATING, self._clock.now())
            self._runs.save(run)
            await self._emit(run, EventType.RUN_PHASE_CHANGED, {"phase": run.phase.value})
        else:
            await self._set_phase(run, RunPhase.INPUT_VALIDATING)

        spec_markdown = self._workspace.read_spec(run.id)
        spec_doc = parse_spec(spec_markdown)
        missing = spec_doc.missing_inputs()
        if missing:
            run.block("input_not_implementation_ready", self._clock.now())
            self._runs.save(run)
            await self._emit(
                run,
                EventType.RUN_BLOCKED,
                {"reason": "input_not_implementation_ready", "missing": missing},
            )
            return None

        self._acceptance.replace_for_run(
            run.id,
            [
                AcceptanceItem(run_id=run.id, acceptance_ref=ac.ref, text=ac.text)
                for ac in spec_doc.acceptance
            ],
        )
        return spec_doc

    async def _gather_and_plan(self, run: ExecutionRun, spec_markdown: str) -> ExecutionPlan:
        await self._set_phase(run, RunPhase.CONTEXT_GATHERING)
        codebase_map = await self._orchestrator.gather_context(run, spec_markdown)
        path = self._workspace.write_artifact(run.id, "context/codebase-map.md", codebase_map)
        await self._emit(
            run,
            EventType.ARTIFACT_CREATED,
            {"kind": "codebase_map", "path": path},
            actor_type=ActorType.MAIN_AGENT,
            actor_id="orchestrator",
        )

        await self._set_phase(run, RunPhase.PLANNING)
        plan = await self._orchestrator.build_plan(run, spec_markdown)
        await self._emit(
            run,
            EventType.PLAN_CREATED,
            {"items": _plan_payload(plan)},
            actor_type=ActorType.MAIN_AGENT,
            actor_id="orchestrator",
        )
        await self._set_phase(run, RunPhase.PLAN_READY)
        return plan

    async def _ensure_worktree(self, run: ExecutionRun) -> None:
        if not run.options.create_isolated_worktree:
            run.attach_workspace(run.repository.path, run.repository.base_branch)
            self._runs.save(run)
            return
        if run.worktree_path:
            return
        ws = self._git.create_worktree(run.repository.path, run.repository.base_branch, run.id)
        run.attach_workspace(ws.worktree_path, ws.branch_name)
        self._runs.save(run)
        await self._emit(
            run,
            EventType.GIT_WORKTREE_CREATED,
            {"worktree_path": ws.worktree_path, "branch": ws.branch_name},
            source=EventSource.GIT,
        )

    async def _coding_loop(
        self, run: ExecutionRun, spec_markdown: str, plan: ExecutionPlan
    ) -> None:
        """CODING → VERIFYING với bounded repair loop, rồi REVIEWING → approval."""
        failure_context: str | None = None
        while True:
            await self._set_phase(run, RunPhase.CODING)
            await self._run_coding_session(run, spec_markdown, plan, failure_context)

            await self._set_phase(run, RunPhase.VERIFYING)
            result = await self._verify(run)
            run.record_verification(result.passed)
            self._runs.save(run)
            if result.passed:
                break

            failure_context = f"{result.summary}\n{result.output_tail}"
            try:
                await self._set_phase(run, RunPhase.REPAIRING)
            except RepairBudgetExceededError:
                run.block("verification_failed_repair_budget_exhausted", self._clock.now())
                self._runs.save(run)
                await self._emit(
                    run,
                    EventType.RUN_BLOCKED,
                    {
                        "reason": "verification_failed_repair_budget_exhausted",
                        "last_failure": result.summary,
                    },
                )
                return

        if not await self._review(run):
            return
        await self._request_approval_or_commit(run)

    async def _run_coding_session(
        self,
        run: ExecutionRun,
        spec_markdown: str,
        plan: ExecutionPlan,
        failure_context: str | None,
    ) -> None:
        prompt = self._orchestrator.build_coding_prompt(run, spec_markdown, plan, failure_context)
        request = CodingExecutionRequest(
            run_id=run.id,
            worktree_path=run.worktree_path or run.repository.path,
            spec_markdown=spec_markdown,
            plan_items=tuple(_plan_payload(plan)),
            task_prompt=prompt,
            max_turns=run.budget.max_coding_turns,
            is_repair=failure_context is not None,
            failure_context=failure_context,
        )
        session_failed: str | None = None
        async for ev in self._coding_agent.execute(request):
            event_type = _CODING_EVENT_TYPES.get(ev.type)
            if event_type is None:
                continue
            await self._emit(
                run,
                event_type,
                ev.payload,
                source=EventSource.CLAUDE_CODE,
                actor_type=ActorType.CODING_AGENT,
                actor_id="coding-executor",
            )
            if ev.type == "session_completed" and not ev.payload.get("success", True):
                session_failed = str(ev.payload.get("error", "coding session failed"))
        if session_failed:
            raise ApplicationError(session_failed)

        changes = self._git.diff_stats(run.worktree_path or run.repository.path)
        await self._emit(
            run,
            EventType.GIT_DIFF_UPDATED,
            {
                "files": [
                    {"path": f.path, "change_type": f.change_type.value} for f in changes.files
                ],
                "additions": changes.additions,
                "deletions": changes.deletions,
            },
            source=EventSource.GIT,
        )

    async def _verify(self, run: ExecutionRun) -> TestResult:
        if not run.options.run_tests:
            return TestResult(passed=True, exit_code=0, summary="tests skipped by config")
        await self._emit(run, EventType.TEST_STARTED, {}, source=EventSource.TEST)
        result = await self._test_runner.run_tests(run.worktree_path or run.repository.path)
        await self._emit(
            run,
            EventType.TEST_COMPLETED if result.passed else EventType.TEST_FAILED,
            {
                "passed": result.passed,
                "exit_code": result.exit_code,
                "summary": result.summary,
                "output_tail": result.output_tail[-2000:],
            },
            source=EventSource.TEST,
        )
        if result.passed:
            self._acceptance.update_statuses(
                run.id, implementation_status="implemented", test_status="tested"
            )
        return result

    async def _review(self, run: ExecutionRun) -> bool:
        """Deterministic review Phase 1 — reviewer subagents là Phase 3.

        Trả False nếu review BLOCK (run đã chuyển BLOCKED)."""
        await self._set_phase(run, RunPhase.REVIEWING)
        await self._emit(
            run,
            EventType.REVIEW_STARTED,
            {"reviewer": "deterministic-gate"},
            actor_type=ActorType.SUBAGENT,
            actor_id="change-reviewer",
        )
        changes = self._git.diff_stats(run.worktree_path or run.repository.path)
        findings: list[dict] = []
        status = "pass"
        if changes.is_empty:
            status = "block"
            findings.append(
                {
                    "severity": "critical",
                    "title": "Không có thay đổi nào được tạo ra",
                    "evidence": ["git diff empty"],
                    "recommended_action": "Kiểm tra coding session logs",
                }
            )
        await self._emit(
            run,
            EventType.REVIEW_COMPLETED,
            {"status": status, "findings": findings},
            actor_type=ActorType.SUBAGENT,
            actor_id="change-reviewer",
        )
        if status == "block":
            run.block("review_block_no_changes", self._clock.now())
            self._runs.save(run)
            await self._emit(run, EventType.RUN_BLOCKED, {"reason": "review_block_no_changes"})
            return False
        self._acceptance.update_statuses(run.id, review_status="pass")
        return True

    async def _request_approval_or_commit(self, run: ExecutionRun) -> None:
        await self._set_phase(run, RunPhase.AWAITING_APPROVAL)
        changes = self._git.diff_stats(run.worktree_path or run.repository.path)
        if not run.options.require_commit_approval:
            run.grant_approval()
            await self._commit_flow(run)
            return
        approval = ApprovalRequest(
            run_id=run.id,
            action=ApprovalAction.COMMIT,
            request_payload={
                "files": len(changes.files),
                "additions": changes.additions,
                "deletions": changes.deletions,
                "branch": run.branch_name,
                "tests": "PASS" if run.verification_passed else "UNKNOWN",
            },
            requested_at=self._clock.now(),
        )
        self._approvals.add(approval)
        await self._emit(
            run,
            EventType.APPROVAL_REQUESTED,
            {
                "approval_id": approval.id,
                "action": approval.action.value,
                **approval.request_payload,
            },
        )

    async def _commit_flow(self, run: ExecutionRun) -> None:
        await self._set_phase(run, RunPhase.COMMITTING)
        await self._emit(run, EventType.GIT_COMMIT_REQUESTED, {}, source=EventSource.GIT)
        title = run.run_title or "agentic implementation run"
        sha = self._git.commit_all(
            run.worktree_path or run.repository.path,
            f"{title}\n\nRun-Id: {run.id}\nSpec-SHA256: {run.spec.sha256}",
        )
        run.record_commit(sha)
        await self._emit(
            run,
            EventType.GIT_COMMIT_COMPLETED,
            {"sha": sha, "branch": run.branch_name},
            source=EventSource.GIT,
        )
        await self._set_phase(run, RunPhase.COMPLETED)
        await self._emit(run, EventType.RUN_COMPLETED, {"commit_sha": sha})

    async def _repair_after_rejection(self, run: ExecutionRun, feedback: str | None) -> None:
        """Reject + feedback → bounded repair loop mới (PLAN.md §52)."""
        try:
            await self._set_phase(run, RunPhase.REPAIRING)
        except RepairBudgetExceededError:
            run.block("rejected_repair_budget_exhausted", self._clock.now())
            self._runs.save(run)
            await self._emit(
                run,
                EventType.RUN_BLOCKED,
                {"reason": "rejected_repair_budget_exhausted", "feedback": feedback},
            )
            return
        spec_markdown = self._workspace.read_spec(run.id)
        plan = await self._orchestrator.build_plan(run, spec_markdown)
        failure_context = f"Human rejected the previous diff. Feedback: {feedback or '(none)'}"
        while True:
            await self._set_phase(run, RunPhase.CODING)
            await self._run_coding_session(run, spec_markdown, plan, failure_context)
            await self._set_phase(run, RunPhase.VERIFYING)
            result = await self._verify(run)
            run.record_verification(result.passed)
            self._runs.save(run)
            if result.passed:
                break
            failure_context = f"{result.summary}\n{result.output_tail}"
            try:
                await self._set_phase(run, RunPhase.REPAIRING)
            except RepairBudgetExceededError:
                run.block("verification_failed_repair_budget_exhausted", self._clock.now())
                self._runs.save(run)
                await self._emit(
                    run,
                    EventType.RUN_BLOCKED,
                    {"reason": "verification_failed_repair_budget_exhausted"},
                )
                return
        if not await self._review(run):
            return
        await self._request_approval_or_commit(run)

    # ── helpers ──────────────────────────────────────────────────────

    async def _set_phase(self, run: ExecutionRun, phase: RunPhase) -> None:
        run.transition_to(phase, self._clock.now())
        self._runs.save(run)
        await self._emit(run, EventType.RUN_PHASE_CHANGED, {"phase": phase.value})

    async def _fail(self, run: ExecutionRun, code: str, message: str) -> None:
        if run.is_terminal or run.phase is RunPhase.BLOCKED:
            return
        try:
            run.fail(code, self._clock.now())
            self._runs.save(run)
        except ExecutionDomainError:
            logger.warning("Cannot mark run %s failed from %s", run.id, run.phase)
            return
        await self._emit(run, EventType.RUN_FAILED, {"error_code": code, "message": message[:2000]})

    async def _emit(
        self,
        run: ExecutionRun,
        event_type: str,
        payload: dict,
        source: str = EventSource.SYSTEM,
        actor_type: str = ActorType.SYSTEM,
        actor_id: str = "control-plane",
    ) -> None:
        await self._events.publish(
            RunEvent(
                run_id=run.id,
                type=event_type,
                source=source,
                actor_type=actor_type,
                actor_id=actor_id,
                payload=payload,
            )
        )


def _plan_payload(plan: ExecutionPlan) -> list[dict]:
    return [
        {
            "id": it.id,
            "title": it.title,
            "acceptance_refs": list(it.acceptance_refs),
            "status": it.status.value,
        }
        for it in plan.items
    ]
