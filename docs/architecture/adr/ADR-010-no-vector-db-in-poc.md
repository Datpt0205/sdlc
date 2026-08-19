# ADR-010: Không dùng vector database trong POC

## Context
"Agent platform thường có vector DB" — nhưng codebase context ở POC được phục vụ
tốt bằng công cụ deterministic.

## Decision
Không Qdrant/embedding store. Codebase context = Claude Code native file/search
tools + ripgrep + repository map + docs/spec files trong run workspace.

## Alternatives
- RAG toàn codebase ngay từ đầu → tốn công index/sync, chất lượng không chứng minh
  hơn native search cho repo local cỡ vừa.

## Consequences
- Chỉ cân nhắc lại khi có use case thật: hàng nghìn docs, knowledge base công ty,
  cross-repo semantic search.
