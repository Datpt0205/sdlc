"""OTel developer observability (P15) — export vào Phoenix local (ADR-007).

Hai lớp telemetry tách biệt: Execution Cockpit đọc run_events; lớp này chỉ cho
developer debug (Phoenix: `uvx arize-phoenix serve`). Phoenix/OTel tắt hoặc
thiếu package → platform vẫn chạy bình thường (requirement kiến trúc).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

from agentic_platform.application.events import RunEvent
from agentic_platform.application.ports import EventPublisherPort
from agentic_platform.infrastructure.config import Settings

logger = logging.getLogger(__name__)


def build_tracer(settings: Settings) -> Any | None:
    """Trả OTel tracer nếu bật + package có; ngược lại None (platform vẫn chạy)."""
    if not settings.otel_enabled:
        return None
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logger.warning(
            "OTEL_ENABLED=true nhưng thiếu package — chạy: uv sync --extra observability"
        )
        return None
    provider = TracerProvider(resource=Resource.create({"service.name": "agentic-control-plane"}))
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_endpoint))
    )
    trace.set_tracer_provider(provider)
    logger.info("OTel tracing → %s", settings.otel_endpoint)
    return trace.get_tracer("agentic_platform")


class TelemetryEventPublisher:
    """Decorator quanh event bus: mỗi RunEvent → một OTel span (correlation qua
    agentic.run_id, PLAN §31). Zero thay đổi ở application layer."""

    def __init__(self, inner: EventPublisherPort, tracer: Any) -> None:
        self._inner = inner
        self._tracer = tracer

    async def publish(self, event: RunEvent) -> RunEvent:
        stamped = await self._inner.publish(event)
        try:
            with self._tracer.start_as_current_span(stamped.type) as span:
                span.set_attribute("agentic.run_id", stamped.run_id)
                span.set_attribute("agentic.sequence", stamped.sequence)
                span.set_attribute("agentic.source", stamped.source)
                span.set_attribute("agentic.actor", stamped.actor_id)
        except Exception:  # noqa: BLE001 — telemetry không được phá pipeline
            logger.debug("OTel span emit failed", exc_info=True)
        return stamped

    def subscribe(self, run_id: str, after_sequence: int = 0) -> AsyncIterator[RunEvent]:
        return self._inner.subscribe(run_id, after_sequence)
