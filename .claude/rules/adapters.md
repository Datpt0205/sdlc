# Rules — adapters (apps/api/src/agentic_platform/adapters/**)

- Adapter implements an application port from `application/ports.py` — nothing else.
- Translate external errors into application/domain errors; never let SDK/driver
  exceptions or response objects cross the adapter boundary.
- No business rules in adapters; only protocol translation.
- Outbound adapters must not import each other — compose via application layer.
- Claude Code raw stream-json schema never leaks past
  `adapters/outbound/claude_code/`; everything is normalized to RunEvent payloads.
- Persistence: `run_events` is append-only — never UPDATE/DELETE history rows.
- Never store secrets/tokens in DB rows or event payloads (redact before persist).
