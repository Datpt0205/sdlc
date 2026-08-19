"""RunPipeline — application service điều phối toàn bộ lifecycle một run.

Main sequence (PLAN.md §25): preflight → validate input → context → plan →
worktree → [coding → verify → review]-loop với bounded repair → approval gate →
commit → completed. Mọi bước emit RunEvent (persist-first) để cockpit
reconstruct realtime; resume dựa trên persisted state, không dựa LLM memory.

Phase 3: review = danh sách ReviewerPort (deterministic trước, LLM sau) trả
structured finding contract; BLOCK finding → repair task, không loop vô hạn.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from collections.abc import Sequence

from agentic_platform.application.dto import (
    CodingExecutionRequest,
    ReviewRequest,
    ReviewResult,
    TestResult,
)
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
    BrowserVerifierPort,
    ClockPort,
    CodingAgentPort,
    EventPublisherPort,
    FigmaContextPort,
    GitHubContextPort,
    GitPort,
    OrchestratorPort,
    ReviewerPort,
    RunRepository,
    TestRunnerPort,
    WorkspacePort,
)
from agentic_platform.application.spec.parser import SpecDocument, parse_spec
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
        reviewers: Sequence[ReviewerPort] = (),
        github_context: GitHubContextPort | None = None,
        figma_context: FigmaContextPort | None = None,
        browser_verifier: BrowserVerifierPort | None = None,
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
        self._reviewers = list(reviewers)
        self._github_context = github_context
        self._figma_context = figma_context
        self._browser_verifier = browser_verifier

    # ── public entrypoints ───────────────────────────────────────────

    async def start(self, run_id: str) -> None:
        """Chạy pipeline từ CREATED đến AWAITING_APPROVAL/terminal/BLOCKED."""
        run = self._runs.get(run_id)
        try:
            await self._emit(run, EventType.RUN_STARTED, {})
            await self._set_phase(run, RunPhase.PREFLIGHT)
            self._git.validate_repository(run.repository.path, run.repository.base_branch)
            await self._run_from_input_validation(run)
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
            await self._run_from_input_validation(run, from_blocked=True)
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
        """Reject + feedback → bounded repair loop mới (PLAN.md §52)."""
        run = self._runs.get(run_id)
        try:
            if not await self._try_repair(
                run, "rejected_repair_budget_exhausted", feedback or "human rejected"
            ):
                return
            spec_markdown = self._workspace.read_spec(run.id)
            plan = await self._orchestrator.build_plan(run, spec_markdown)
            failure_context = f"Human rejected the previous diff. Feedback: {feedback or '(none)'}"
            if await self._code_verify_review_loop(run, spec_markdown, plan, failure_context):
                await self._request_approval_or_commit(run)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Run %s repair-after-rejection crashed", run_id)
            await self._fail(run, "INTERNAL", str(exc))

    async def cancel(self, run_id: str) -> None:
        run = self._runs.get(run_id)
        run.cancel(self._clock.now())
        self._runs.save(run)
        await self._emit(run, EventType.RUN_CANCELLED, {"phase": run.phase.value})

    def _load_approval(self, run_id: str, approval_id: str) -> tuple[ExecutionRun, ApprovalRequest]:
        run = self._runs.get(run_id)
        approval = self._approvals.get(approval_id)
        if approval.run_id != run.id:
            raise NotFoundError("Approval không thuộc run này")
        return run, approval

    # ── pipeline stages ──────────────────────────────────────────────

    async def _run_from_input_validation(
        self, run: ExecutionRun, from_blocked: bool = False
    ) -> None:
        spec_doc = await self._validate_input(run, from_blocked)
        if spec_doc is None:
            return  # BLOCKED
        await self._set_phase(run, RunPhase.INPUT_READY)
        plan, spec_with_context = await self._gather_and_plan(run, spec_doc.markdown)
        await self._ensure_worktree(run)
        if await self._code_verify_review_loop(run, spec_with_context, plan, None):
            await self._request_approval_or_commit(run)

    async def _validate_input(
        self, run: ExecutionRun, from_blocked: bool = False
    ) -> SpecDocument | None:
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

    async def _gather_and_plan(
        self, run: ExecutionRun, spec_markdown: str
    ) -> tuple[ExecutionPlan, str]:
        """→ (plan, spec + external context) — GitHub/Figma context là optional."""
        await self._set_phase(run, RunPhase.CONTEXT_GATHERING)
        spec_with_context = spec_markdown
        spec_with_context += await self._fetch_github_context(run)
        spec_with_context += await self._fetch_figma_context(run)
        codebase_map = await self._orchestrator.gather_context(run, spec_with_context)
        path = self._workspace.write_artifact(run.id, "context/codebase-map.md", codebase_map)
        await self._emit(
            run,
            EventType.ARTIFACT_CREATED,
            {"kind": "codebase_map", "path": path},
            actor_type=ActorType.MAIN_AGENT,
            actor_id="orchestrator",
        )

        await self._set_phase(run, RunPhase.PLANNING)
        plan = await self._orchestrator.build_plan(run, spec_with_context)
        await self._emit(
            run,
            EventType.PLAN_CREATED,
            {"items": _plan_payload(plan)},
            actor_type=ActorType.MAIN_AGENT,
            actor_id="orchestrator",
        )
        await self._set_phase(run, RunPhase.PLAN_READY)
        return plan, spec_with_context

    async def _fetch_github_context(self, run: ExecutionRun) -> str:
        """P12: đọc issue/PR context; lỗi → warning, không giết run."""
        url = run.context.github_context_url
        if not url or self._github_context is None:
            return ""
        await self._emit(
            run,
            EventType.MCP_TOOL_STARTED,
            {"server": "github", "action": "fetch_context", "url": url},
            source=EventSource.MCP,
        )
        try:
            markdown = await self._github_context.fetch_context(url)
        except Exception as exc:  # noqa: BLE001 — context optional
            await self._emit(
                run,
                EventType.MCP_TOOL_FAILED,
                {"server": "github", "error": str(exc)[:500]},
                source=EventSource.MCP,
            )
            return ""
        path = self._workspace.write_artifact(run.id, "inputs/github-context.md", markdown)
        await self._emit(
            run,
            EventType.MCP_TOOL_COMPLETED,
            {"server": "github", "artifact": path},
            source=EventSource.MCP,
        )
        await self._emit(run, EventType.ARTIFACT_CREATED, {"kind": "github_context", "path": path})
        return f"\n\n## External context (GitHub)\n{markdown}"

    async def _fetch_figma_context(self, run: ExecutionRun) -> str:
        """P13: figma-context-agent — normalize design context, context quarantine."""
        url = run.context.figma_url
        if not url or self._figma_context is None:
            return ""
        await self._emit(
            run,
            EventType.MCP_TOOL_STARTED,
            {"server": "figma", "action": "fetch_context", "url": url},
            source=EventSource.MCP,
        )
        try:
            context = await self._figma_context.fetch_context(url)
        except Exception as exc:  # noqa: BLE001 — tiếp tục nếu spec đủ thông tin
            await self._emit(
                run,
                EventType.MCP_TOOL_FAILED,
                {"server": "figma", "error": str(exc)[:500]},
                source=EventSource.MCP,
            )
            return ""
        path = self._workspace.write_artifact(
            run.id, "inputs/figma-context.json", json.dumps(context, ensure_ascii=False, indent=2)
        )
        await self._emit(
            run,
            EventType.MCP_TOOL_COMPLETED,
            {"server": "figma", "artifact": path, "nodes": len(context.get("nodes", []))},
            source=EventSource.MCP,
        )
        await self._emit(run, EventType.ARTIFACT_CREATED, {"kind": "figma_context", "path": path})
        summary = json.dumps(context, ensure_ascii=False)[:3000]
        return f"\n\n## Design context (Figma, normalized)\n```json\n{summary}\n```"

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

    async def _code_verify_review_loop(
        self,
        run: ExecutionRun,
        spec_markdown: str,
        plan: ExecutionPlan,
        failure_context: str | None,
    ) -> bool:
        """CODING → VERIFYING → REVIEWING với bounded repair.

        True = sẵn sàng cho approval; False = run đã BLOCKED."""
        while True:
            await self._set_phase(run, RunPhase.CODING)
            await self._run_coding_session(run, spec_markdown, plan, failure_context)

            await self._set_phase(run, RunPhase.VERIFYING)
            result = await self._verify(run)
            run.record_verification(result.passed)
            self._runs.save(run)
            if not result.passed:
                failure_context = f"Tests failed:\n{result.summary}\n{result.output_tail}"
                if not await self._try_repair(
                    run, "verification_failed_repair_budget_exhausted", result.summary
                ):
                    return False
                continue

            block_context = await self._review(run, spec_markdown, plan)
            if block_context is not None:
                failure_context = block_context
                if not await self._try_repair(
                    run, "review_block_repair_budget_exhausted", block_context[:500]
                ):
                    return False
                continue
            return True

    async def _try_repair(self, run: ExecutionRun, blocked_reason: str, detail: str) -> bool:
        """Chuyển sang REPAIRING nếu còn budget; hết budget → BLOCKED, trả False."""
        try:
            await self._set_phase(run, RunPhase.REPAIRING)
            return True
        except RepairBudgetExceededError:
            run.block(blocked_reason, self._clock.now())
            self._runs.save(run)
            await self._emit(
                run,
                EventType.RUN_BLOCKED,
                {"reason": blocked_reason, "detail": detail[:1000]},
            )
            return False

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
        if not result.passed:
            return result

        # P14: browser verification khi worktree có Playwright setup
        target = run.worktree_path or run.repository.path
        if self._browser_verifier is not None and self._browser_verifier.applicable(target):
            await self._emit(
                run, EventType.TEST_STARTED, {"kind": "browser"}, source=EventSource.TEST
            )
            browser_result = await self._browser_verifier.run(target)
            await self._emit(
                run,
                EventType.TEST_COMPLETED if browser_result.passed else EventType.TEST_FAILED,
                {
                    "kind": "browser",
                    "passed": browser_result.passed,
                    "summary": browser_result.summary,
                    "output_tail": browser_result.output_tail[-2000:],
                },
                source=EventSource.TEST,
            )
            if not browser_result.passed:
                return browser_result

        self._acceptance.update_statuses(
            run.id, implementation_status="implemented", test_status="tested"
        )
        return result

    async def _review(
        self, run: ExecutionRun, spec_markdown: str, plan: ExecutionPlan
    ) -> str | None:
        """Chạy mọi ReviewerPort, emit findings, ghi artifact.

        Trả None nếu không có BLOCK; ngược lại trả failure context cho repair."""
        await self._set_phase(run, RunPhase.REVIEWING)
        target = run.worktree_path or run.repository.path
        changes = self._git.diff_stats(target)
        request = ReviewRequest(
            run_id=run.id,
            worktree_path=target,
            spec_markdown=spec_markdown,
            diff_text=self._git.diff_text(target),
            changed_paths=tuple(f.path for f in changes.files),
            acceptance_refs=tuple(a.acceptance_ref for a in self._acceptance.list_for_run(run.id)),
            plan_items=tuple(_plan_payload(plan)),
            tests_passed=run.verification_passed,
        )
        await self._emit(
            run,
            EventType.REVIEW_STARTED,
            {"reviewers": [r.name for r in self._reviewers]},
        )

        results: list[ReviewResult] = []
        for reviewer in self._reviewers:
            result = await reviewer.review(request)
            results.append(result)
            await self._emit(
                run,
                EventType.REVIEW_COMPLETED,
                {
                    "reviewer": result.reviewer,
                    "status": result.status,
                    "summary": result.summary,
                    "findings": [dataclasses.asdict(f) for f in result.findings],
                },
                actor_type=ActorType.SUBAGENT,
                actor_id=result.reviewer,
            )

        artifact_path = self._workspace.write_artifact(
            run.id,
            "findings/review.json",
            json.dumps([dataclasses.asdict(r) for r in results], ensure_ascii=False, indent=2),
        )
        await self._emit(
            run,
            EventType.ARTIFACT_CREATED,
            {"kind": "review_findings", "path": artifact_path},
        )

        blocked = [r for r in results if r.status == "block"]
        has_warning = any(r.status == "warning" for r in results)
        aggregate = "block" if blocked else ("warning" if has_warning else "pass")
        self._acceptance.update_statuses(run.id, review_status=aggregate)
        if not blocked:
            return None
        lines = ["Review BLOCK findings — fix these without weakening gates:"]
        for r in blocked:
            for f in r.findings:
                lines.append(
                    f"- [{r.reviewer}/{f.severity}] {f.title}"
                    + (f" (evidence: {'; '.join(f.evidence[:3])})" if f.evidence else "")
                    + (f" → {f.recommended_action}" if f.recommended_action else "")
                )
        return "\n".join(lines)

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
