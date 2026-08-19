# Rules — frontend (apps/web)

- TypeScript strict; `pnpm typecheck` must stay green. No `any` unless justified.
- Server state = TanStack Query; live execution = native EventSource (SSE) reducer;
  no Redux.
- UI never invents progress — every status/progress element derives from real
  RunEvent data. No fake timers.
- Never render raw/private chain-of-thought; only observable execution metadata
  (plan, actors, tool metadata, files, findings, tests, approvals).
- Design language: white background + single green accent (see
  `app/globals.css` tokens), no icon-emoji noise, Vietnamese labels for operators.
- API calls go through `lib/api.ts` — no fetch scattered in components.
