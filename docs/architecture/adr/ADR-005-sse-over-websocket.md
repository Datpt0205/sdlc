# ADR-005: SSE thay vì WebSocket cho execution stream

## Context
Telemetry chủ yếu một chiều server→browser; command (approve/cancel) là HTTP POST.

## Decision
SSE (`GET /api/runs/{id}/events`) với `id: <sequence>` mỗi event; client gửi
`Last-Event-ID` khi reconnect → backend replay từ DB rồi subscribe live bus.

## Alternatives
- WebSocket → phức tạp hơn, không cần bidirectional ở POC.
- Polling → mất realtime, tốn query.

## Consequences
- Native EventSource, auto-reconnect, dễ debug/proxy.
- Nếu sau này cần interactive steering liên tục → cân nhắc WebSocket riêng.
