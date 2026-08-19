# ADR-002: Claude Code là coding executor sau CodingAgentPort

## Context
Cần executor đọc/sửa/chạy source thật, có tool use, skill, hook, subagent.

## Decision
`CodingAgentPort` với 2 adapter: `ClaudeCodeCliAdapter` (CLI `claude -p
--output-format stream-json`, Phase 1) và `ClaudeAgentSdkAdapter` (Phase 7, nếu cần).
Thêm `MockCodingAgentAdapter` cho test/demo không cần Claude CLI/API key.

## Alternatives
- Gọi Anthropic API trực tiếp + tự viết tool loop → tái phát minh Claude Code.
- Chỉ dùng SDK ngay từ đầu → chậm chứng minh end-to-end local.

## Consequences
- Domain không biết lệnh `claude` là gì; đổi executor = một adapter mới.
- Cần contract test: fixture stream-json → normalized events.
