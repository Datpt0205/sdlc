# ADR-001: Deep Agents là orchestration adapter, không phải domain

## Context
Cần một harness cho planning/subagents/skills/HITL. Deep Agents (LangChain) cung cấp
sẵn các primitive này, nhưng agent framework đổi API nhanh.

## Decision
Deep Agents chỉ sống ở adapter layer sau `OrchestratorPort`. Phase 1 dùng
`SimplePlannerOrchestrator` deterministic; Phase 2 thêm `DeepAgentsAdapter`.
Domain/application không import `deepagents`/`langchain`/`langgraph`.

## Alternatives
- Build orchestrator quanh Deep Agents API trực tiếp → lock-in, khó test không LLM.
- Tự viết agent loop → tốn công, mất HITL/checkpoint có sẵn.

## Consequences
- Đổi harness không phá domain; business state test được không cần LLM.
- Phải viết event normalizer từ Deep Agents stream → RunEvent (Phase 2).
