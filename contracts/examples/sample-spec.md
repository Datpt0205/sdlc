# Feature: Add health endpoint

## Goal

Thêm endpoint `GET /health` trả về trạng thái service để hạ tầng monitoring
kiểm tra liveness.

## In Scope

- Endpoint `GET /health` trong app hiện có.
- Automated test cho endpoint.

## Out of Scope

- Readiness/dependency checks (DB, external services).
- Authentication cho endpoint này.

## Acceptance Criteria

- AC-01: `GET /health` trả về HTTP 200.
- AC-02: Response JSON đúng bằng `{"status": "ok"}`.
- AC-03: Có automated test cho endpoint và test pass.

## API / Data Contract

```http
GET /health
200 OK
Content-Type: application/json

{"status": "ok"}
```

## Constraints

- Không thêm dependency mới.
- Tuân theo pattern route hiện có trong repo.
