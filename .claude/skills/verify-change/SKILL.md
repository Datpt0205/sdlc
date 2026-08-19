---
name: verify-change
description: Chuỗi verification chuẩn sau khi sửa code — dùng trước khi báo "xong" bất kỳ implementation task nào, hoặc khi cần chẩn đoán test đỏ.
---

# verify-change

## Sequence (dừng ở bước đỏ đầu tiên, sửa, chạy lại từ bước đó)

```bash
# backend touched (từ apps/api)
uv run ruff format .          # 1. format
uv run ruff check .           # 2. lint
uv run mypy src               # 3. type check
uv run pytest tests/unit -q   # 4. targeted unit tests
uv run pytest -q              # 5. full nếu thay đổi cross-module

# frontend touched (từ apps/web)
pnpm lint && pnpm typecheck && pnpm build
```

## Diễn giải kết quả

- Test fail vì code mới → sửa code, không sửa test cho "qua chuyện".
- Test fail vì environment (thiếu dep, port bận) → phân loại rõ là environment
  issue trong report, đừng nhận là code bug.
- Acceptance criteria nào chưa có test → liệt kê rõ, không im lặng.

## Output

Bảng: gate → PASS/FAIL, evidence (số test, lỗi cụ thể), AC coverage còn thiếu.
