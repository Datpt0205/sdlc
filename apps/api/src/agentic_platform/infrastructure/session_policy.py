"""Policy cho coding session của Claude Code — allowlist Bash + hook chặn.

Vì sao cần: `--permission-mode acceptEdits` chỉ tự duyệt việc SỬA FILE; mọi lệnh
Bash vẫn đòi người bấm duyệt, mà print mode không có ai bấm nên bị từ chối sạch
— agent không chạy nổi pytest để tự kiểm chứng việc mình làm.

Cách giải: sinh một file settings per-machine rồi truyền `--settings` cho CLI:
- `permissions.allow`: danh sách hẹp các lệnh kiểm chứng (test/lint/build/git đọc).
- `permissions.deny` + PreToolUse hook: chặn cứng lệnh phá hoại và mọi đường ghi
  ra ngoài (commit/push) — những thứ đó chỉ được đi qua approval gate của
  platform (ADR-008). Deterministic rule sống ở đây, không nằm trong prompt.
"""

from __future__ import annotations

import json
from pathlib import Path

# Lệnh agent được tự chạy: chỉ để KIỂM CHỨNG việc nó vừa làm.
ALLOWED_BASH: tuple[str, ...] = (
    # tests
    "Bash(pytest:*)",
    "Bash(python -m pytest:*)",
    "Bash(py -m pytest:*)",
    "Bash(uv run pytest:*)",
    "Bash(npm test:*)",
    "Bash(npm run test:*)",
    "Bash(pnpm test:*)",
    "Bash(pnpm run test:*)",
    "Bash(yarn test:*)",
    "Bash(go test:*)",
    # lint / typecheck / build
    "Bash(ruff:*)",
    "Bash(uv run ruff:*)",
    "Bash(mypy:*)",
    "Bash(uv run mypy:*)",
    "Bash(tsc:*)",
    "Bash(npx tsc:*)",
    "Bash(npm run lint:*)",
    "Bash(npm run build:*)",
    "Bash(npm run typecheck:*)",
    "Bash(pnpm lint:*)",
    "Bash(pnpm build:*)",
    "Bash(pnpm typecheck:*)",
    # git chỉ-đọc, để agent tự soi thay đổi của chính nó
    "Bash(git status:*)",
    "Bash(git diff:*)",
    "Bash(git log:*)",
    "Bash(git show:*)",
)

# Chặn cứng: mọi đường ghi ra ngoài + lệnh phá hoại. Trùng tinh thần
# .claude/hooks/pre_tool_guard.py, khai báo hai lớp cho chắc.
DENIED_BASH: tuple[str, ...] = (
    "Bash(git commit:*)",
    "Bash(git push:*)",
    "Bash(git reset --hard:*)",
    "Bash(git clean:*)",
    "Bash(gh pr:*)",
    "Bash(gh release:*)",
    "Bash(rm -rf:*)",
    "Bash(npm publish:*)",
    "Bash(npm install -g:*)",
    "Bash(pip install:*)",
)


def build_session_settings(repo_root: Path, hook_script: Path | None) -> dict:
    """Nội dung file settings truyền cho `claude --settings`."""
    settings: dict = {
        "permissions": {
            "allow": list(ALLOWED_BASH),
            "deny": list(DENIED_BASH),
        }
    }
    if hook_script is not None and hook_script.is_file():
        settings["hooks"] = {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": f'python "{hook_script}"'}],
                }
            ]
        }
    return settings


def write_session_settings(data_dir: Path, repo_root: Path) -> str:
    """Ghi file settings (per-machine, dùng lại cho mọi run) và trả path."""
    hook = repo_root / ".claude" / "hooks" / "pre_tool_guard.py"
    target = data_dir / "claude-session-settings.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(build_session_settings(repo_root, hook), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return str(target)
