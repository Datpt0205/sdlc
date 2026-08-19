---
name: architecture-guard
description: Enforce Clean Architecture + DDD + Hexagonal khi sửa apps/api — dùng TRƯỚC khi viết code chạm domain/application/adapters, hoặc khi review một diff nghi vi phạm dependency rule.
---

# architecture-guard

## Đọc trước

1. `docs/architecture/dependency-rules.md`
2. `docs/architecture/architecture.md`
3. ADR liên quan trong `docs/architecture/adr/` (ít nhất ADR-001, 002, 011, 012)

## Checklist trước khi sửa code

- Thay đổi thuộc bounded context nào (execution/planning/workspace/approval)?
- Layer đích: domain / application / adapter / infrastructure?
- Import mới có đi đúng chiều `domain ← application ← adapters ← infrastructure`?
- Domain sắp import framework? → DỪNG, chuyển logic sang đúng layer.
- Business logic sắp nằm trong route handler/ORM model/React component? → chuyển
  vào use case/domain.
- Adapter mới có implement đúng một port trong `application/ports.py`?

## Verify sau khi sửa

```bash
cd apps/api
uv run pytest tests/unit/test_dependency_rules.py -q
uv run ruff check .
```

## Output

Báo cáo: layer touched, port thay đổi (nếu có), vi phạm phát hiện + cách đã xử lý.
Nếu buộc phải phá rule → KHÔNG tự quyết, nêu rõ trade-off và dừng chờ human.
