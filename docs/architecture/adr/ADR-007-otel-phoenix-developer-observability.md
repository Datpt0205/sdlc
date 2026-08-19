# ADR-007: OpenTelemetry + Phoenix cho developer observability

## Context
Cần debug LLM latency, tool calls, token usage — khác với product telemetry
(Execution Cockpit) mà end-user nhìn.

## Decision
Hai lớp tách biệt: (1) Cockpit đọc `run_events` append-only; (2) OTel spans export
vào Arize Phoenix local (`uvx arize-phoenix serve`) — chỉ cho developer.
Correlation qua attribute `agentic.run_id`. Phase 6 mới bật đầy đủ.

## Alternatives
- Dùng Phoenix làm cockpit luôn → UI không kiểm soát được, lộ nội bộ LLM.
- Không OTel → khó debug multi-actor execution.

## Consequences
- Phoenix tắt thì platform vẫn chạy (requirement kiến trúc).
- `Span` object không được chui vào domain.
