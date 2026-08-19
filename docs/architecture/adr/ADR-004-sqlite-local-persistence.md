# ADR-004: SQLite (WAL) cho local persistence

## Context
POC local single-user cần lưu run metadata, append-only events, approvals.

## Decision
SQLite + SQLAlchemy 2.x + Alembic, WAL mode. File lớn (spec, diff, artifacts)
lưu filesystem `.local-data/runs/<id>/`, DB chỉ giữ metadata + path + hash.

## Alternatives
- Postgres → bắt Docker chạy, quá nặng cho POC.
- JSON file thuần → mất query/ordering/transaction cho event replay.

## Consequences
- Zero-setup, dễ backup/reset. Repository port giữ nguyên → đổi Postgres sau
  không ảnh hưởng domain.
- Domain KHÔNG được viết phụ thuộc SQLite.
