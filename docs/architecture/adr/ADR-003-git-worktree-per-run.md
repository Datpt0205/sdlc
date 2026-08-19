# ADR-003: Git worktree cô lập cho mỗi run

## Context
Coding agent auto-edit không được đụng main working tree của người dùng.

## Decision
Mỗi run: `git worktree add .local-worktrees/<repo>/<run-id> -b agent/<run-id>`
từ base branch. Claude Code cwd = worktree. Commit chỉ xảy ra trong worktree
sau approval.

## Alternatives
- Clone repo mới mỗi run → chậm, tốn disk, mất local config.
- Edit thẳng main tree + stash → rủi ro phá code dở của user.

## Consequences
- Diff/review/rollback an toàn; nhiều run song song không giẫm nhau.
- Cần cleanup worktree khi run kết thúc/xoá.
