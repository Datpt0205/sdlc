# Dependency Rules (BẮT BUỘC — có test gate)

```text
Domain  ←  Application  ←  Adapters  ←  Infrastructure
```

Import chỉ được đi từ phải sang trái. Gate tự động:
`apps/api/tests/unit/test_dependency_rules.py` quét import của từng layer — vi phạm là test đỏ.

## Allowed

| Layer | Được import |
|---|---|
| `domain/*` | stdlib only (dataclasses, enum, datetime, uuid, typing…) |
| `application/*` | domain + stdlib |
| `adapters/outbound/*` | application ports + domain + SDK/driver tương ứng |
| `adapters/inbound/*` | application use cases + DTO + framework web |
| `infrastructure/*` | mọi thứ (composition root nối dây) |

## Forbidden (ví dụ cụ thể)

```text
domain  → fastapi, sqlalchemy, langchain, deepagents, anthropic, mcp, pydantic, subprocess, httpx
application → sqlalchemy (concrete), subprocess, fastapi
adapters/outbound/persistence → adapters/outbound/claude_code (adapter chéo nhau qua application)
```

## Quy tắc adapter

- Adapter implement đúng một (nhóm) port trong `application/ports.py`.
- Dịch external error → `application.errors.*` / domain error; không leak
  exception/response object của SDK ra ngoài adapter.
- Không chứa business rule — chỉ dịch protocol.

## Quy tắc domain

- Entity chỉ chứa business invariant; không I/O, không env, không clock trực tiếp
  (nhận `now` qua tham số hoặc `ClockPort` từ application).
- Domain error độc lập framework (`domain/execution/errors.py`).

## Vì sao

Để có thể: đổi Deep Agents → harness khác, đổi Claude Code → executor khác,
đổi SQLite → Postgres, đổi FastAPI → gì đó khác — mà **không rewrite domain**,
và test toàn bộ business state của một run **không cần LLM**.
