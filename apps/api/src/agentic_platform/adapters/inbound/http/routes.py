"""HTTP API + SSE — inbound adapter (PLAN.md §26, §27)."""

from __future__ import annotations

import contextlib
import json
from typing import TYPE_CHECKING

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from agentic_platform.application.errors import (
    ApplicationError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
)
from agentic_platform.domain.approval.approval import ApprovalAlreadyResolvedError
from agentic_platform.domain.execution.errors import ExecutionDomainError

from .schemas import (
    ApprovalResponse,
    CreateRunBody,
    DiffResponse,
    ResolveApprovalBody,
    ResolveInputsBody,
    RunDetailResponse,
    RunSummaryResponse,
)

if TYPE_CHECKING:
    from agentic_platform.infrastructure.composition_root import Container

router = APIRouter(prefix="/api")


def _container(request: Request) -> Container:
    return request.app.state.container  # type: ignore[no-any-return]


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, InvalidInputError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, ConflictError | ApprovalAlreadyResolvedError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ExecutionDomainError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ApplicationError):
        return HTTPException(status_code=500, detail=str(exc))
    return HTTPException(status_code=500, detail="internal error")


@router.post("/runs", response_model=RunSummaryResponse, status_code=201)
async def create_run(body: CreateRunBody, request: Request) -> RunSummaryResponse:
    c = _container(request)
    try:
        run = await c.create_run.execute(body.to_input())
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    c.tasks.start_pipeline(run.id)
    return RunSummaryResponse.from_domain(run)


@router.get("/runs", response_model=list[RunSummaryResponse])
async def list_runs(request: Request) -> list[RunSummaryResponse]:
    c = _container(request)
    return [RunSummaryResponse.from_domain(r) for r in c.queries.list_runs()]


@router.get("/runs/{run_id}", response_model=RunDetailResponse)
async def get_run(run_id: str, request: Request) -> RunDetailResponse:
    c = _container(request)
    try:
        return RunDetailResponse.from_snapshot(c.queries.get_snapshot(run_id))
    except NotFoundError as exc:
        raise _http_error(exc) from exc


@router.get("/runs/{run_id}/events")
async def stream_events(
    run_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    after: int = 0,
) -> StreamingResponse:
    c = _container(request)
    try:
        c.queries.get_snapshot(run_id)
    except NotFoundError as exc:
        raise _http_error(exc) from exc

    after_sequence = after
    if last_event_id:
        with contextlib.suppress(ValueError):
            after_sequence = max(after_sequence, int(last_event_id))

    async def event_stream():
        async for ev in c.event_bus.subscribe(run_id, after_sequence):
            if await request.is_disconnected():
                break
            data = json.dumps(
                {
                    "event_id": ev.event_id,
                    "run_id": ev.run_id,
                    "sequence": ev.sequence,
                    "timestamp": ev.timestamp,
                    "type": ev.type,
                    "source": ev.source,
                    "actor_type": ev.actor_type,
                    "actor_id": ev.actor_id,
                    "payload": ev.payload,
                },
                ensure_ascii=False,
            )
            yield f"id: {ev.sequence}\nevent: {ev.type}\ndata: {data}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/runs/{run_id}/cancel", response_model=RunSummaryResponse)
async def cancel_run(run_id: str, request: Request) -> RunSummaryResponse:
    c = _container(request)
    c.tasks.cancel_pipeline(run_id)
    try:
        await c.pipeline.cancel(run_id)
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    return RunSummaryResponse.from_domain(c.queries.get_snapshot(run_id).run)


@router.post("/runs/{run_id}/inputs", response_model=RunSummaryResponse)
async def resolve_blocked_inputs(
    run_id: str, body: ResolveInputsBody, request: Request
) -> RunSummaryResponse:
    """Bổ sung input cho run BLOCKED rồi resume (PLAN.md §26)."""
    c = _container(request)
    try:
        snap = c.queries.get_snapshot(run_id)
        if body.spec_path:
            c.workspace.ingest_spec(run_id, body.spec_path)
        c.tasks.resume_pipeline(run_id)
        return RunSummaryResponse.from_domain(snap.run)
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc


@router.post("/runs/{run_id}/approvals/{approval_id}", response_model=ApprovalResponse)
async def resolve_approval(
    run_id: str, approval_id: str, body: ResolveApprovalBody, request: Request
) -> ApprovalResponse:
    c = _container(request)
    try:
        if body.decision == "approve":
            approval = await c.pipeline.approve(run_id, approval_id, body.feedback)
        elif body.decision == "reject":
            approval = await c.pipeline.reject(run_id, approval_id, body.feedback)
            # repair loop chạy nền, không giữ request
            c.tasks.start_repair(run_id, body.feedback)
        else:
            raise InvalidInputError(f"decision không hợp lệ: {body.decision}")
    except (
        ApplicationError,
        ExecutionDomainError,
        ApprovalAlreadyResolvedError,
    ) as exc:
        raise _http_error(exc) from exc
    return ApprovalResponse.from_domain(approval)


@router.get("/runs/{run_id}/diff", response_model=DiffResponse)
async def get_diff(run_id: str, request: Request) -> DiffResponse:
    c = _container(request)
    try:
        diff = c.queries.get_diff(run_id)
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    return DiffResponse(
        files=list(diff.files),
        additions=diff.additions,
        deletions=diff.deletions,
        text=diff.text,
    )


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}
