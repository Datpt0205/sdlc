# Feature: Add health endpoint

## Goal

Thêm route `GET /health` vào demo app để kiểm tra liveness.

## In Scope

- Route `/health` trong `app.py` (dùng decorator `@route` sẵn có).
- Automated test cho route mới trong `tests/`.

## Out of Scope

- Dependency checks, authentication.

## Acceptance Criteria

- AC-01: `handle("/health")` trả về status 200.
- AC-02: Body trả về đúng bằng `{"status": "ok"}`.
- AC-03: Có automated test cho route và toàn bộ test suite pass.

## Constraints

- Không thêm dependency mới.
- Theo pattern route hiện có trong `app.py`.
