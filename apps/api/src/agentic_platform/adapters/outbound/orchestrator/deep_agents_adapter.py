"""DeepAgentsOrchestratorAdapter — OrchestratorPort qua LangChain Deep Agents (P8).

Model cấu hình dạng "provider:model" (init_chat_model của LangChain):
    openai:gpt-4.1 | anthropic:claude-sonnet-4-5 | openrouter/ollama tương tự
→ orchestrator KHÔNG khoá vào Anthropic (PLAN §4.3); coding executor vẫn là
Claude Code, tách biệt hoàn toàn.

Mọi lỗi LLM/model/key → fallback SimplePlannerOrchestrator + log warning:
orchestrator hỏng không được giết run (failure transparency, PLAN §53).
Agent chỉ có read-only repo tools (ADR-012 tinh thần: reasoning, không sửa code).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from agentic_platform.adapters.outbound.orchestrator.simple_planner import (
    SimplePlannerOrchestrator,
)
from agentic_platform.application.spec.parser import parse_spec
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.planning.plan import ExecutionPlan, PlanItem

logger = logging.getLogger(__name__)

_IGNORED_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".next", "dist", ".local-data"}
_MAX_FILE_BYTES = 40_000
_MAX_LIST = 300
_RECURSION_LIMIT = 60


class PlanItemModel(BaseModel):
    id: str = Field(description="Task id dạng T-01, T-02…")
    title: str = Field(description="Một implementation task cụ thể, ngắn gọn")
    acceptance_refs: list[str] = Field(
        default_factory=list, description="Các AC-xx mà task này cover"
    )


class PlanModel(BaseModel):
    """Implementation plan — mọi acceptance criterion phải được ≥1 task cover."""

    items: list[PlanItemModel]


def _make_repo_tools(repo_root: str) -> list:
    """Read-only tools sandbox trong repo — agent không được sửa source."""
    root = Path(repo_root).resolve()

    def _safe(rel_path: str) -> Path:
        target = (root / rel_path).resolve()
        if root != target and root not in target.parents:
            raise ValueError(f"path ngoài repository: {rel_path}")
        return target

    def list_repo_files(subdir: str = "") -> str:
        """List files/dirs trong repository (relative paths), tối đa 300 entries."""
        base = _safe(subdir)
        lines: list[str] = []
        for p in sorted(base.rglob("*")):
            rel = p.relative_to(root)
            if any(part in _IGNORED_DIRS for part in rel.parts):
                continue
            if len(rel.parts) > 4:
                continue
            lines.append(str(rel) + ("/" if p.is_dir() else ""))
            if len(lines) >= _MAX_LIST:
                lines.append(f"... (truncated at {_MAX_LIST})")
                break
        return "\n".join(lines) or "(empty)"

    def read_repo_file(path: str) -> str:
        """Đọc nội dung một file trong repository (tối đa 40KB)."""
        target = _safe(path)
        if not target.is_file():
            return f"(not a file: {path})"
        data = target.read_bytes()[:_MAX_FILE_BYTES]
        return data.decode("utf-8", errors="replace")

    def search_repo(pattern: str) -> str:
        """Tìm regex pattern trong các file text của repository; trả path:line:text."""
        try:
            rx = re.compile(pattern)
        except re.error as exc:
            return f"(regex lỗi: {exc})"
        hits: list[str] = []
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root)
            if not p.is_file() or any(part in _IGNORED_DIRS for part in rel.parts):
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{rel}:{i}: {line.strip()[:160]}")
                    if len(hits) >= 100:
                        return "\n".join(hits + ["... (truncated)"])
        return "\n".join(hits) or "(no matches)"

    return [list_repo_files, read_repo_file, search_repo]


class DeepAgentsOrchestratorAdapter:
    def __init__(self, model: str, recursion_limit: int = _RECURSION_LIMIT) -> None:
        self._model = model
        self._recursion_limit = recursion_limit
        self._fallback = SimplePlannerOrchestrator()

    # ── OrchestratorPort ─────────────────────────────────────────────

    async def gather_context(self, run: ExecutionRun, spec_markdown: str) -> str:
        prompt = (
            "You are the codebase-explorer of an agentic coding control plane.\n"
            "Using ONLY the read-only repo tools, explore the repository and write a\n"
            "concise markdown 'codebase map' RELEVANT to the approved spec below:\n"
            "modules/bounded contexts involved, files likely affected, existing\n"
            "patterns to reuse, and risks. Do not propose code. Final answer =\n"
            "the markdown document only.\n\n"
            f"## Approved spec\n{spec_markdown}"
        )
        try:
            content, _ = await self._run_agent(run, prompt, response_format=None)
            if content.strip():
                return content
            raise ValueError("empty context from agent")
        except Exception as exc:  # noqa: BLE001 — orchestrator lỗi không được giết run
            logger.warning("DeepAgents gather_context fallback: %s", exc)
            return await self._fallback.gather_context(run, spec_markdown)

    async def build_plan(self, run: ExecutionRun, spec_markdown: str) -> ExecutionPlan:
        doc = parse_spec(spec_markdown)
        refs = [ac.ref for ac in doc.acceptance]
        prompt = (
            "You are the implementation planner of an agentic coding control plane.\n"
            "Read the approved spec and (briefly, if needed) the repository, then\n"
            "produce an implementation plan as structured output.\n"
            "Rules:\n"
            f"- EVERY acceptance criterion ({', '.join(refs)}) must be covered by ≥1 task.\n"
            "- Tasks must be small, concrete, ordered; ids T-01, T-02, ...\n"
            "- Do NOT invent requirements beyond the spec.\n\n"
            f"## Approved spec\n{spec_markdown}"
        )
        try:
            _, structured = await self._run_agent(run, prompt, response_format=PlanModel)
            if not isinstance(structured, PlanModel) or not structured.items:
                raise ValueError("agent không trả structured plan")
            plan = ExecutionPlan(
                run_id=run.id,
                items=[
                    PlanItem(
                        id=item.id or f"T-{i:02d}",
                        title=item.title,
                        acceptance_refs=tuple(item.acceptance_refs),
                    )
                    for i, item in enumerate(structured.items, 1)
                ],
            )
            return _ensure_coverage(plan, refs)
        except Exception as exc:  # noqa: BLE001
            logger.warning("DeepAgents build_plan fallback: %s", exc)
            return await self._fallback.build_plan(run, spec_markdown)

    def build_coding_prompt(
        self,
        run: ExecutionRun,
        spec_markdown: str,
        plan: ExecutionPlan,
        failure_context: str | None = None,
    ) -> str:
        # Prompt cho coding executor là deterministic — không cần LLM
        return self._fallback.build_coding_prompt(run, spec_markdown, plan, failure_context)

    # ── internals ────────────────────────────────────────────────────

    async def _run_agent(
        self, run: ExecutionRun, prompt: str, response_format: type | None
    ) -> tuple[str, Any]:
        from deepagents import create_deep_agent

        agent = create_deep_agent(
            model=self._model,
            tools=_make_repo_tools(run.worktree_path or run.repository.path),
            system_prompt=(
                "You are a read-only analysis agent inside a coding control plane. "
                "Never attempt to modify files; you only read, search and reason."
            ),
            response_format=response_format,
        )
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": prompt}]},
            config={"recursion_limit": self._recursion_limit},
        )
        content = _last_text(result)
        return content, result.get("structured_response")


def _ensure_coverage(plan: ExecutionPlan, refs: list[str]) -> ExecutionPlan:
    """AC nào model bỏ sót → thêm task cover để acceptance-gate không block oan."""
    covered: set[str] = set()
    for item in plan.items:
        covered.update(item.acceptance_refs)
    missing = [r for r in refs if r not in covered]
    if missing:
        plan.items.append(
            PlanItem(
                id=f"T-{len(plan.items) + 1:02d}",
                title=f"Cover remaining acceptance criteria: {', '.join(missing)}",
                acceptance_refs=tuple(missing),
            )
        )
    return plan


def _last_text(result: dict) -> str:
    messages = result.get("messages") or []
    if not messages:
        return ""
    content = getattr(messages[-1], "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(block.get("text", ""))
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
    return str(content)
