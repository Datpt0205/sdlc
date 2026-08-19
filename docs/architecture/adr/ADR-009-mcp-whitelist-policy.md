# ADR-009: MCP whitelist policy

## Context
MCP server cộng đồng nhiều nhưng mỗi server thêm attack surface + context bloat.

## Decision
POC chỉ whitelist: **GitHub official** (read ALLOW, write ASK, merge/delete DENY),
**Figma official** (read-only, conditional khi run có design), **Playwright**
(optional — ưu tiên CLI/test trước MCP). Không add MCP mới khi chưa review source
+ có use case rõ.

## Alternatives
- Mở tự do → không kiểm soát được tool schema, permission, security.

## Consequences
- Local git dùng Git adapter, KHÔNG dùng GitHub MCP cho `git status`.
- Thêm MCP mới = sửa policy này + permission table trong settings.
