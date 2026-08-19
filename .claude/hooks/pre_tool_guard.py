"""PreToolUse hook — chặn lệnh nguy hiểm (PLAN.md §14.2, ADR-008).

Claude Code gọi hook này trước mỗi Bash tool call, truyền JSON qua stdin.
Deterministic rule sống ở đây, không phải trong prompt.
"""

from __future__ import annotations

import json
import re
import sys

DENY_PATTERNS: list[tuple[str, str]] = [
    (r"git\s+push\s+.*(--force|-f)\b", "git push --force bị cấm"),
    (r"git\s+reset\s+--hard", "git reset --hard bị cấm — dùng branch/worktree mới"),
    (r"rm\s+-rf\s+(/|~|\$HOME|[A-Za-z]:\\)", "rm -rf ngoài workspace bị cấm"),
    (r"\bdel\s+/[sq]", "del /s bị cấm"),
    (r"\bformat\s+[a-z]:", "format ổ đĩa bị cấm"),
    (r"git\s+clean\s+-[a-z]*f", "git clean -f bị cấm — có thể xoá file chưa track"),
    (r"(curl|wget|irm|iwr)\s+[^|;]*\|\s*(sh|bash|iex)", "pipe-to-shell bị cấm"),
    (r"npm\s+install\s+(-g|--global)", "global install cần human approval"),
]


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0  # không parse được thì không chặn bừa

    if payload.get("tool_name") != "Bash":
        return 0
    command = str(payload.get("tool_input", {}).get("command", ""))

    for pattern, reason in DENY_PATTERNS:
        if re.search(pattern, command, re.IGNORECASE):
            print(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": reason,
                        }
                    }
                )
            )
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
