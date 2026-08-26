# Feature: Version endpoint

## Goal

Thêm route `GET /version` để client biết đang gọi bản nào của demo app.

## In Scope

- Hằng số `APP_VERSION` trong `app.py`.
- Route `/version` dùng decorator `@route` sẵn có.
- Automated test cho route mới.

## Out of Scope

- Đọc version từ file/env, semver parsing, changelog.

## Acceptance Criteria

- AC-01: `handle("/version")` trả về status 200.
- AC-02: Body có dạng `{"version": APP_VERSION}` với `APP_VERSION` là chuỗi khác rỗng.
- AC-03: Có automated test cho route và toàn bộ test suite pass.

## API / Data Contract

```
GET /version → 200 {"version": "<semver>"}
```

## Constraints

- Không thêm dependency mới.
- Theo đúng pattern route hiện có trong `app.py`.
