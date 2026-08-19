---
name: frontend-from-figma
description: Implement UI bám Figma design — dùng khi implementation task là UI và run có Figma context artifact (figma-context.json) hoặc Figma MCP khả dụng. (Phase 5 — MCP chưa bật thì skill này chỉ dùng phần token/reuse.)
---

# frontend-from-figma

## Procedure

1. Consume normalized Figma context từ run workspace
   (`.local-data/runs/<id>/inputs/figma-context.json`) hoặc Figma MCP — KHÔNG tự
   duyệt cả Figma tree.
2. Identify design tokens (màu, spacing, type scale) → map vào tokens hiện có
   trong `apps/web/app/globals.css`; không hardcode hex rải rác.
3. **Reuse existing components first** — tìm trong `apps/web/components/` trước
   khi tạo mới.
4. Map design component → code component, ghi lại mapping trong report.
5. Implement responsive + interaction states (hover/focus/empty/loading/error).
6. Verify bằng browser/screenshot test (Playwright khi Phase 5 bật; trước đó:
   `pnpm build` + mô tả manual check).
7. Report các intentional deviation so với design + lý do.

## Cấm

- Bịa design khi thiếu context — thiếu thì BLOCKED, yêu cầu bổ sung.
- Import UI library mới ngoài stack đã chọn (Tailwind) mà không hỏi.
