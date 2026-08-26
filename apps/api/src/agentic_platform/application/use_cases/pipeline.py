"""RunPipeline — application service điều phối toàn bộ lifecycle một run.

Main sequence (PLAN.md §25): preflight → validate input → context → plan →
worktree → [coding → verify → review]-loop với bounded repair → approval gate →
commit → completed. Mọi bước emit RunEvent (persist-first) để cockpit
reconstruct realtime; resume dựa trên persisted state, không dựa LLM memory.

Phase 3: review = danh sách ReviewerPort (deterministic trước, LLM sau) trả
structured finding contract; BLOCK finding → repair task, không loop vô hạn.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import os
from collections.abc import Sequence

from agentic_platform.application.dto import (
    CapabilityBundle,
    CapabilitySelection,
    CodingExecutionRequest,
    CodingSessionRecord,
    PullRequestRequest,
    ReviewRequest,
    ReviewResult,
    RunArtifact,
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
    ArtifactRepository,
    BrowserVerifierPort,
    CapabilityCatalogPort,
    ClockPort,
    CodingAgentPort,
    CodingSessionRepository,
    EventPublisherPort,
    FigmaContextPort,
    GitHubContextPort,
    GitHubWritePort,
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
    ModelBudgetExceededError,
    RepairBudgetExceededError,
    SubagentBudgetExceededError,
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
        github_write: GitHubWritePort | None = None,
        figma_context: FigmaContextPort | None = None,
        browser_verifier: BrowserVerifierPort | None = None,
        artifacts: ArtifactRepository | None = None,
        coding_sessions: CodingSessionRepository | None = None,
        capabilities: CapabilityCatalogPort | None = None,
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
        self._github_write = github_write
        self._figma_context = figma_context
        self._browser_verifier = browser_verifier
        self._artifacts = artifacts
        self._coding_sessions = coding_sessions
        self._capabilities = capabilities

    # ── public entrypoints ───────────────────────────────────────────

    async def start(self, run_id: str) -> None:
        """Chạy pipeline từ CREATED đến AWAITING_APPROVAL/terminal/BLOCKED."""
        run = self._runs.get(run_id)
        try:
            async with asyncio.timeout(_runtime_budget_seconds(run)):
                await self._emit(run, EventType.RUN_STARTED, {})
                await self._set_phase(run, RunPhase.PREFLIGHT)
                self._git.validate_repository(run.repository.path, run.repository.base_branch)
                await self._run_from_input_validation(run)
        except TimeoutError:
            await self._budget_exceeded(run, "runtime")
        except (SubagentBudgetExceededError, ModelBudgetExceededError) as exc:
            await self._budget_exceeded(run, "subagents_or_cost", str(exc))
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
            async with asyncio.timeout(_runtime_budget_seconds(run)):
                await self._run_from_input_validation(run, from_blocked=True)
        except TimeoutError:
            await self._budget_exceeded(run, "runtime")
        except (SubagentBudgetExceededError, ModelBudgetExceededError) as exc:
            await self._budget_exceeded(run, "subagents_or_cost", str(exc))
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
            async with asyncio.timeout(_runtime_budget_seconds(run)):
                if not await self._try_repair(
                    run, "rejected_repair_budget_exhausted", feedback or "human rejected"
                ):
                    return
                spec_markdown = self._workspace.read_spec(run.id)
                plan = await self._orchestrator.build_plan(run, spec_markdown)
                failure_context = (
                    f"Human rejected the previous diff. Feedback: {feedback or '(none)'}"
                )
                if await self._code_verify_review_loop(run, spec_markdown, plan, failure_context):
                    await self._request_approval_or_commit(run)
        except TimeoutError:
            await self._budget_exceeded(run, "runtime")
        except (SubagentBudgetExceededError, ModelBudgetExceededError) as exc:
            await self._budget_exceeded(run, "subagents_or_cost", str(exc))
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
        if not await self._baseline_is_green(run):
            return  # BLOCKED — môi trường hỏng sẵn, chưa tiêu một đồng model nào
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
        await self._write_artifact(
            run,
            "codebase_map",
            "context/codebase-map.md",
            codebase_map,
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
        await self._register_artifact(run, "github_context", "inputs/github-context.md", path)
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
        await self._register_artifact(run, "figma_context", "inputs/figma-context.json", path)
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

    async def _baseline_is_green(self, run: ExecutionRun) -> bool:
        """Chạy test một lượt TRƯỚC khi code.

        Suite đã đỏ từ trước ⇒ hạ tầng/cấu hình chưa sẵn sàng, không phải lỗi
        agent. Chặn ngay tại đây có hai cái lợi: không đốt tiền model cho thứ
        agent sửa không được, và về sau mọi test đỏ đều quy được về thay đổi của
        agent thay vì phải đoán."""
        if not run.options.run_tests:
            return True
        await self._emit(run, EventType.TEST_STARTED, {"kind": "baseline"}, source=EventSource.TEST)
        result = await self._test_runner.run_tests(
            run.worktree_path or run.repository.path,
            run.repository.path,
            run.options.test_command,
        )
        await self._emit(
            run,
            EventType.TEST_COMPLETED if result.passed else EventType.TEST_FAILED,
            {
                "kind": "baseline",
                "passed": result.passed,
                "exit_code": result.exit_code,
                "summary": result.summary,
                "output_tail": result.output_tail[-2000:],
            },
            source=EventSource.TEST,
        )
        if result.passed:
            return True

        run.block("baseline_tests_failing", self._clock.now())
        self._runs.save(run)
        await self._emit(
            run,
            EventType.RUN_BLOCKED,
            {
                "reason": "baseline_tests_failing",
                "detail": result.summary[:500],
                "exit_code": result.exit_code,
                "hint": (
                    "Test suite đã đỏ trước khi agent chạm vào code. Sửa lệnh test "
                    "trong Cấu hình nâng cao (thu hẹp scope), đặt TEST_ENV_FILE cho "
                    "credentials, hoặc tắt 'Chạy tests' nếu chưa dựng được môi trường."
                ),
                "output_tail": result.output_tail[-2000:],
            },
        )
        return False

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
                if result.environment_error:
                    # Môi trường test hỏng — agent sửa code không cứu được, đừng
                    # đốt repair budget; dừng lại để human chỉnh lệnh test.
                    await self._block_environment(run, result)
                    return False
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

    async def _block_environment(self, run: ExecutionRun, result: TestResult) -> None:
        """Lỗi môi trường ⇒ BLOCKED chờ human, không phải repair loop."""
        run.block("test_environment_error", self._clock.now())
        self._runs.save(run)
        await self._emit(
            run,
            EventType.RUN_BLOCKED,
            {
                "reason": "test_environment_error",
                "detail": result.summary[:500],
                "exit_code": result.exit_code,
                "hint": (
                    "Đặt 'Lệnh chạy test' trong Cấu hình nâng cao cho đúng repo này, "
                    "hoặc tắt 'Chạy tests' nếu chưa dựng được môi trường."
                ),
                "output_tail": result.output_tail[-2000:],
            },
        )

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
        bundle = await self._attach_capabilities(run)
        request = CodingExecutionRequest(
            run_id=run.id,
            worktree_path=run.worktree_path or run.repository.path,
            spec_markdown=spec_markdown,
            plan_items=tuple(_plan_payload(plan)),
            task_prompt=prompt,
            max_turns=run.budget.max_coding_turns,
            is_repair=failure_context is not None,
            failure_context=failure_context,
            plugin_dir=bundle.plugin_dir,
            mcp_config_path=bundle.mcp_config_path,
        )
        session = CodingSessionRecord(
            run_id=run.id,
            session_index=self._next_session_index(run),
            provider="coding-executor",
            is_repair=failure_context is not None,
            started_at=self._clock.now().isoformat(),
        )
        if self._coding_sessions is not None:
            session = self._coding_sessions.start(session)

        session_failed: str | None = None
        turns = input_tokens = output_tokens = 0
        cost_usd = 0.0
        event_count = 0
        try:
            async for ev in self._coding_agent.execute(request):
                event_count += 1

                # Log step count every 10 events to detect long loops (step 90+ issue)
                if event_count % 10 == 0:
                    logger.info("Coding session step %d (turns: %d)", event_count, turns)
                if event_count > 100:
                    logger.warning("Coding session exceeded 100 steps (potential infinite loop)")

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
                if ev.type == "subagent_started":
                    run.record_subagent()  # vượt budget ⇒ dừng ngay giữa session
                if ev.type == "usage":
                    turns = int(ev.payload.get("turns") or 0)
                    input_tokens = int(ev.payload.get("input_tokens") or 0)
                    output_tokens = int(ev.payload.get("output_tokens") or 0)
                    cost_usd = float(ev.payload.get("cost_usd") or 0.0)
                if ev.type == "session_completed" and not ev.payload.get("success", True):
                    session_failed = str(ev.payload.get("error", "coding session failed"))
                    logger.warning(
                        "Coding session failed after %d events (turns: %d): %s",
                        event_count, turns, session_failed
                    )
        except Exception as e:
            session_failed = f"Coding session error after {event_count} events: {str(e)}"
            logger.exception("Coding session crashed: %s", session_failed)
        finally:
            if self._coding_sessions is not None:
                self._coding_sessions.finish(
                    dataclasses.replace(
                        session,
                        completed_at=self._clock.now().isoformat(),
                        success=session_failed is None,
                        turns=turns,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        cost_usd=cost_usd,
                        error=session_failed,
                    )
                )
        # Cost chỉ quan sát được ở cuối session (CLI báo tổng) ⇒ chặn session KẾ TIẾP.
        run.record_model_cost(cost_usd)
        self._runs.save(run)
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

    async def _attach_capabilities(self, run: ExecutionRun) -> CapabilityBundle:
        """Skill/subagent/MCP human đã chọn → bundle NGOÀI worktree cho session này."""
        selected = run.context.capabilities
        if self._capabilities is None or selected.is_empty:
            return CapabilityBundle()
        bundle = self._capabilities.build_bundle(
            run.id,
            CapabilitySelection(
                skills=selected.skills,
                agents=selected.agents,
                mcp_servers=selected.mcp_servers,
            ),
        )
        await self._emit(
            run,
            EventType.CAPABILITIES_ATTACHED,
            {
                "skills": list(bundle.skills),
                "agents": list(bundle.agents),
                "mcp_servers": list(bundle.mcp_servers),
                # chỉ TÊN biến môi trường còn thiếu, không bao giờ giá trị (ADR-009)
                "missing_env": list(bundle.missing_env),
            },
        )
        return bundle

    def _next_session_index(self, run: ExecutionRun) -> int:
        if self._coding_sessions is None:
            return 0
        return len(self._coding_sessions.list_for_run(run.id))

    async def _verify(self, run: ExecutionRun) -> TestResult:
        if not run.options.run_tests:
            return TestResult(passed=True, exit_code=0, summary="tests skipped by config")
        await self._emit(run, EventType.TEST_STARTED, {}, source=EventSource.TEST)
        result = await self._test_runner.run_tests(
            run.worktree_path or run.repository.path,
            run.repository.path,
            run.options.test_command,
        )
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
            await self._store_browser_artifacts(run, browser_result)
            if not browser_result.passed:
                return browser_result

        self._acceptance.update_statuses(
            run.id, implementation_status="implemented", test_status="tested"
        )
        return result

    async def _store_browser_artifacts(self, run: ExecutionRun, result: TestResult) -> None:
        """P14 DoD: screenshot/trace do Playwright sinh ra → artifact của run."""
        for source in result.artifact_paths:
            name = os.path.basename(source)
            try:
                await self._copy_artifact(
                    run, "browser_evidence", f"artifacts/browser/{name}", source
                )
            except ApplicationError as exc:  # artifact phụ, không giết run
                logger.warning("Không copy được browser artifact %s: %s", source, exc)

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

        await self._write_artifact(
            run,
            "review_findings",
            "findings/review.json",
            json.dumps([dataclasses.asdict(r) for r in results], ensure_ascii=False, indent=2),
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
        wants_external_write = run.options.allow_github_write
        # Fail closed: external write (push/PR) LUÔN cần human duyệt, kể cả khi
        # run tắt commit approval (ADR-008).
        if not run.options.require_commit_approval and not wants_external_write:
            run.grant_approval()
            await self._commit_flow(run)
            return
        payload: dict = {
            "files": len(changes.files),
            "additions": changes.additions,
            "deletions": changes.deletions,
            "branch": run.branch_name,
            "tests": "PASS" if run.verification_passed else "UNKNOWN",
        }
        if wants_external_write:
            payload.update(
                {
                    "create_pr": self._github_write is not None,
                    "remote": self._git.remote_url(run.worktree_path or run.repository.path),
                    "pr_base": run.repository.base_branch,
                }
            )
        approval = ApprovalRequest(
            run_id=run.id,
            action=ApprovalAction.CREATE_PR if wants_external_write else ApprovalAction.COMMIT,
            request_payload=payload,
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
        self._runs.save(run)
        await self._emit(
            run,
            EventType.GIT_COMMIT_COMPLETED,
            {"sha": sha, "branch": run.branch_name},
            source=EventSource.GIT,
        )
        try:
            await self._external_write(run)
        except ApplicationError as exc:
            # Commit đã có thật — báo lỗi to, không im lặng COMPLETED.
            await self._emit(
                run,
                EventType.ERROR_RAISED,
                {"stage": "external_write", "message": str(exc)[:1000], "commit_sha": sha},
            )
            await self._fail(run, "EXTERNAL_WRITE_FAILED", str(exc))
            return
        await self._set_phase(run, RunPhase.COMPLETED)
        await self._emit(
            run,
            EventType.RUN_COMPLETED,
            {
                "commit_sha": sha,
                "pushed": run.pushed,
                "pull_request_url": run.pull_request_url,
            },
        )

    async def _external_write(self, run: ExecutionRun) -> None:
        """Push branch + tạo PR — CHỈ chạy sau approval (ADR-008, PLAN §40 Phase 5)."""
        if not run.options.allow_github_write:
            return
        target = run.worktree_path or run.repository.path
        branch = run.branch_name or run.repository.base_branch
        remote = self._git.remote_url(target)
        if not remote:
            raise ApplicationError(
                "allow_github_write bật nhưng repo không có remote 'origin' — "
                "thêm remote hoặc tắt tuỳ chọn tạo PR"
            )
        await self._emit(
            run,
            EventType.GIT_PUSH_REQUESTED,
            {"remote": remote, "branch": branch},
            source=EventSource.GIT,
        )
        self._git.push_branch(target, branch)
        run.record_push()
        self._runs.save(run)
        await self._emit(
            run,
            EventType.GIT_PUSH_COMPLETED,
            {"remote": remote, "branch": branch},
            source=EventSource.GIT,
        )
        if self._github_write is None:
            return
        request = PullRequestRequest(
            remote_url=remote,
            head_branch=branch,
            base_branch=run.repository.base_branch,
            title=run.run_title or f"Agentic run {run.id[:8]}",
            body=self._pull_request_body(run),
        )
        await self._emit(
            run,
            EventType.GITHUB_PR_REQUESTED,
            {"head": branch, "base": request.base_branch},
            source=EventSource.MCP,
        )
        url = await self._github_write.create_pull_request(request)
        run.record_pull_request(url)
        self._runs.save(run)
        await self._emit(
            run,
            EventType.GITHUB_PR_CREATED,
            {"url": url, "head": branch, "base": request.base_branch},
            source=EventSource.MCP,
        )

    def _pull_request_body(self, run: ExecutionRun) -> str:
        """Body deterministic từ evidence của run — không nhờ model viết."""
        items = self._acceptance.list_for_run(run.id)
        lines = [
            "Tạo tự động bởi Local Agentic Coding Control Plane sau human approval.",
            "",
            f"- Run: `{run.id}`",
            f"- Spec SHA-256: `{run.spec.sha256}`",
            f"- Commit: `{run.commit_sha}`",
            f"- Tests: {'PASS' if run.verification_passed else 'UNKNOWN'}",
            f"- Repair loops: {run.repair_loops_used}",
        ]
        if items:
            lines += ["", "## Acceptance criteria"]
            lines += [
                f"- `{it.acceptance_ref}` — impl: {it.implementation_status}, "
                f"test: {it.test_status}, review: {it.review_status}"
                for it in items
            ]
        return "\n".join(lines)

    # ── helpers ──────────────────────────────────────────────────────

    async def _write_artifact(
        self,
        run: ExecutionRun,
        kind: str,
        relative_path: str,
        content: str,
        actor_type: str = ActorType.SYSTEM,
        actor_id: str = "control-plane",
    ) -> str:
        """Ghi artifact + index vào DB + emit event — một đường duy nhất."""
        path = self._workspace.write_artifact(run.id, relative_path, content)
        await self._register_artifact(run, kind, relative_path, path, actor_type, actor_id)
        return path

    async def _copy_artifact(
        self, run: ExecutionRun, kind: str, relative_path: str, source_path: str
    ) -> str:
        path = self._workspace.copy_artifact(run.id, relative_path, source_path)
        await self._register_artifact(run, kind, relative_path, path)
        return path

    async def _register_artifact(
        self,
        run: ExecutionRun,
        kind: str,
        relative_path: str,
        path: str,
        actor_type: str = ActorType.SYSTEM,
        actor_id: str = "control-plane",
    ) -> None:
        if self._artifacts is not None:
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            self._artifacts.add(
                RunArtifact(
                    run_id=run.id,
                    kind=kind,
                    path=path,
                    relative_path=relative_path,
                    size_bytes=size,
                    created_at=self._clock.now().isoformat(),
                )
            )
        await self._emit(
            run,
            EventType.ARTIFACT_CREATED,
            {"kind": kind, "path": path},
            actor_type=actor_type,
            actor_id=actor_id,
        )

    async def _budget_exceeded(self, run: ExecutionRun, kind: str, detail: str = "") -> None:
        """Budget cứng (PLAN.md §37) — dừng run, không để chạy vô hạn."""
        message = detail or f"{kind} budget exceeded"
        await self._emit(
            run,
            EventType.BUDGET_EXCEEDED,
            {
                "kind": kind,
                "detail": message[:500],
                "max_runtime_minutes": run.budget.max_runtime_minutes,
                "max_subagents": run.budget.max_subagents,
                "max_model_budget_usd": run.budget.max_model_budget_usd,
                "subagents_used": run.subagents_used,
                "model_cost_usd": round(run.model_cost_usd, 6),
            },
        )
        await self._fail(run, "BUDGET_EXCEEDED", message)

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


def _runtime_budget_seconds(run: ExecutionRun) -> float:
    """Wall-clock trần cho một lượt chạy pipeline (PLAN.md §37)."""
    return max(1, run.budget.max_runtime_minutes) * 60.0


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
