"""HTTP API + SSE — inbound adapter (PLAN.md §26, §27)."""

from __future__ import annotations

import binascii
import contextlib
import json
import os
from base64 import b64decode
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
    ArtifactResponse,
    CapabilityResponse,
    CodingSessionResponse,
    CreateRunBody,
    DefaultsResponse,
    DiffResponse,
    InstallCapabilityBody,
    OverviewResponse,
    ResolveApprovalBody,
    ResolveInputsBody,
    RetentionBody,
    RetentionResponse,
    RunComparisonResponse,
    RunDetailResponse,
    RunMetricsResponse,
    RunSummaryResponse,
    SpecSummaryResponse,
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


@router.get("/runs/compare", response_model=RunComparisonResponse)
async def compare_runs(a: str, b: str, request: Request) -> RunComparisonResponse:
    """Run comparison (PLAN.md §40 Phase 6) — cùng định nghĩa metric cho cả hai."""
    c = _container(request)
    try:
        metrics_a, metrics_b = c.queries.compare(a, b)
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    return RunComparisonResponse(
        a=RunMetricsResponse.from_domain(metrics_a),
        b=RunMetricsResponse.from_domain(metrics_b),
    )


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


@router.get("/runs/{run_id}/artifacts", response_model=list[ArtifactResponse])
async def list_artifacts(run_id: str, request: Request) -> list[ArtifactResponse]:
    c = _container(request)
    try:
        artifacts = c.queries.list_artifacts(run_id)
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    return [ArtifactResponse.from_domain(a) for a in artifacts]


@router.get("/runs/{run_id}/sessions", response_model=list[CodingSessionResponse])
async def list_coding_sessions(run_id: str, request: Request) -> list[CodingSessionResponse]:
    c = _container(request)
    try:
        sessions = c.queries.list_coding_sessions(run_id)
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    return [CodingSessionResponse.from_domain(s) for s in sessions]


@router.get("/runs/{run_id}/metrics", response_model=RunMetricsResponse)
async def get_metrics(run_id: str, request: Request) -> RunMetricsResponse:
    c = _container(request)
    try:
        return RunMetricsResponse.from_domain(c.queries.get_metrics(run_id))
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc


@router.post("/maintenance/retention", response_model=RetentionResponse)
async def run_retention(body: RetentionBody, request: Request) -> RetentionResponse:
    """Archive + purge run đã terminal quá hạn giữ (PLAN.md §40 Phase 6)."""
    c = _container(request)
    try:
        report = c.retention.execute(body.retention_days)
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    return RetentionResponse.from_domain(report)


@router.get("/overview", response_model=OverviewResponse)
async def get_overview(request: Request, recent: int = 20) -> OverviewResponse:
    """Dashboard: đếm run theo trạng thái + usage + trace mới nhất."""
    c = _container(request)
    return OverviewResponse.from_domain(c.queries.get_overview(min(max(recent, 1), 100)))


@router.get("/defaults", response_model=DefaultsResponse)
async def get_defaults(request: Request) -> DefaultsResponse:
    """Repo + danh sách spec dựng sẵn để form New Run không phải gõ path."""
    c = _container(request)
    return DefaultsResponse(
        repository_path=c.settings.default_repository,
        base_branch=c.settings.default_base_branch,
        specs=[SpecSummaryResponse.from_domain(s) for s in c.specs.list_specs()],
    )


@router.get("/capabilities", response_model=list[CapabilityResponse])
async def list_capabilities(request: Request) -> list[CapabilityResponse]:
    """Skill/subagent/MCP có thể gắn vào run (đọc từ .claude/ + .mcp.json)."""
    c = _container(request)
    try:
        items = c.capabilities.list_all()
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    # env_ready: chỉ kiểm tra biến CÓ tồn tại hay không, không đọc giá trị (ADR-009)
    return [
        CapabilityResponse.from_domain(
            info, env_ready=all(os.environ.get(name) for name in info.requires_env)
        )
        for info in items
    ]


@router.post("/capabilities", response_model=CapabilityResponse, status_code=201)
async def install_capability(body: InstallCapabilityBody, request: Request) -> CapabilityResponse:
    """Thêm skill (.md/.zip) hoặc subagent (.md) vào catalog từ UI."""
    c = _container(request)
    try:
        content = b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _http_error(InvalidInputError(f"content_base64 không hợp lệ: {exc}")) from exc
    try:
        info = c.capabilities.install(body.kind, body.filename, content, body.overwrite)
    except (ApplicationError, ExecutionDomainError) as exc:
        raise _http_error(exc) from exc
    return CapabilityResponse.from_domain(
        info, env_ready=all(os.environ.get(name) for name in info.requires_env)
    )


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}
