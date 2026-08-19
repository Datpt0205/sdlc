"""CreateRunUseCase — validate input contract, ingest spec, persist run."""

from __future__ import annotations

import os

from agentic_platform.application.dto import CreateRunInput
from agentic_platform.application.errors import InvalidInputError
from agentic_platform.application.events import (
    ActorType,
    EventSource,
    EventType,
    RunEvent,
)
from agentic_platform.application.ports import (
    ClockPort,
    EventPublisherPort,
    GitPort,
    RunRepository,
    WorkspacePort,
)
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import (
    ExecutionBudget,
    RepositoryLocation,
    RunContext,
    RunOptions,
    new_run_id,
)


class CreateRunUseCase:
    def __init__(
        self,
        runs: RunRepository,
        git: GitPort,
        workspace: WorkspacePort,
        events: EventPublisherPort,
        clock: ClockPort,
    ) -> None:
        self._runs = runs
        self._git = git
        self._workspace = workspace
        self._events = events
        self._clock = clock

    async def execute(self, data: CreateRunInput) -> ExecutionRun:
        if not os.path.isdir(data.repository_path):
            raise InvalidInputError(f"repository_path không tồn tại: {data.repository_path}")
        if not os.path.isfile(data.spec_path):
            raise InvalidInputError(f"spec_path không tồn tại: {data.spec_path}")
        self._git.validate_repository(data.repository_path, data.base_branch)

        run_id = new_run_id()
        spec_ref = self._workspace.ingest_spec(run_id, data.spec_path)

        run = ExecutionRun(
            id=run_id,
            repository=RepositoryLocation(
                path=os.path.abspath(data.repository_path),
                base_branch=data.base_branch,
            ),
            spec=spec_ref,
            context=RunContext(
                figma_url=data.figma_url,
                github_context_url=data.github_context_url,
                additional_context_paths=data.additional_context_paths,
            ),
            options=RunOptions(
                create_isolated_worktree=data.create_isolated_worktree,
                require_commit_approval=data.require_commit_approval,
                run_tests=data.run_tests,
                allow_github_write=data.allow_github_write,
            ),
            budget=ExecutionBudget(
                max_coding_turns=data.max_coding_turns,
                max_repair_loops=data.max_repair_loops,
                max_runtime_minutes=data.max_runtime_minutes,
            ),
            run_title=data.run_title,
            model_profile=data.model_profile,
            created_at=self._clock.now(),
        )
        self._runs.add(run)
        await self._events.publish(
            RunEvent(
                run_id=run.id,
                type=EventType.RUN_CREATED,
                source=EventSource.SYSTEM,
                actor_type=ActorType.SYSTEM,
                actor_id="control-plane",
                payload={
                    "repository": run.repository.path,
                    "base_branch": run.repository.base_branch,
                    "spec_sha256": run.spec.sha256,
                    "run_title": run.run_title,
                },
            )
        )
        return run
