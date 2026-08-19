# ADR-011: Spec Kit / BMAD ở upstream, không nằm trong core

## Context
Spec Kit và BMAD là spec-authoring workflow. Platform này là implementation
control plane.

## Decision
Không chạy command, không giữ state machine, không bắt target repo cài Spec Kit/BMAD.
Chúng (cùng Jira/Confluence/BA) là upstream producer; artifact được normalize về
Markdown spec theo `contracts/` rồi đưa vào run. Nếu sau này cần importer → viết
input-normalization adapter, không leak concept của chúng vào domain.

## Alternatives
- Embed Spec Kit/BMAD lifecycle → duplicate vai trò BA, POC phải debug thêm
  N framework, scope creep thành full SDLC platform.

## Consequences
- Một spec tốt dùng được bất kể sinh từ tool nào.
- ADR này + ADR-006 là hàng rào chống scope creep — đọc trước khi đề xuất "thêm
  nút Generate Spec".
