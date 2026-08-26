# Feature: Echo endpoint có validate

## Goal

Thêm route `GET /echo` nhận query đơn giản và trả lại nội dung, có kiểm tra đầu vào —
bài test khó hơn `/health` vì buộc phải đổi chữ ký `handle()`.

## In Scope

- `handle(path, params=None)` nhận thêm tham số truy vấn dạng dict, mặc định rỗng.
- Route `/echo` trả lại giá trị `msg`.
- Validate: thiếu `msg` hoặc `msg` rỗng → 400.
- Automated test cho cả nhánh hợp lệ và nhánh lỗi.

## Out of Scope

- Parse query string từ URL thật, encoding, rate limit.

## Acceptance Criteria

- AC-01: `handle("/echo", {"msg": "hi"})` trả về `(200, {"echo": "hi"})`.
- AC-02: `handle("/echo", {})` và `handle("/echo", {"msg": ""})` đều trả status 400
  với body chứa khoá `error`.
- AC-03: Các route cũ (`/hello`, path không tồn tại) vẫn hành xử như trước —
  test suite hiện có phải pass nguyên vẹn.

## API / Data Contract

```
GET /echo?msg=hi  → 200 {"echo": "hi"}
GET /echo         → 400 {"error": "..."}
```

## Constraints

- Không thêm dependency mới.
- Không phá vỡ chữ ký `handle(path)` đang dùng ở test cũ — tham số mới phải có
  giá trị mặc định.
