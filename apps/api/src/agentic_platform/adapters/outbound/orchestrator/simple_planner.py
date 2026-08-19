"""SimplePlannerOrchestrator — OrchestratorPort deterministic cho Phase 1.

Phase 2 thay bằng DeepAgentsAdapter (ADR-001) mà không đổi application contract.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from agentic_platform.application.spec.parser import parse_spec
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.planning.plan import ExecutionPlan, PlanItem

_IGNORED_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".next", "dist"}


class SimplePlannerOrchestrator:
    async def gather_context(self, run: ExecutionRun, spec_markdown: str) -> str:
        return await asyncio.to_thread(self._build_codebase_map, run.repository.path)

    async def build_plan(self, run: ExecutionRun, spec_markdown: str) -> ExecutionPlan:
        doc = parse_spec(spec_markdown)
        items = [
            PlanItem(id="T-00", title="Validate implementation input", acceptance_refs=()),
            PlanItem(id="T-01", title="Inspect repository & existing patterns"),
        ]
        for i, ac in enumerate(doc.acceptance, start=2):
            items.append(
                PlanItem(
                    id=f"T-{i:02d}",
                    title=f"Implement & test {ac.ref}: {ac.text[:80]}",
                    acceptance_refs=(ac.ref,),
                )
            )
        items.append(
            PlanItem(
                id=f"T-{len(doc.acceptance) + 2:02d}",
                title="Run deterministic verification gates",
                acceptance_refs=tuple(ac.ref for ac in doc.acceptance),
            )
        )
        return ExecutionPlan(run_id=run.id, items=items)

    def build_coding_prompt(
        self,
        run: ExecutionRun,
        spec_markdown: str,
        plan: ExecutionPlan,
        failure_context: str | None = None,
    ) -> str:
        parts = [
            "You are the coding executor of an agentic control plane.",
            "Implement ONLY what the approved spec below requires.",
            "Work inside the current directory (an isolated git worktree).",
            "Add or update automated tests for every acceptance criterion.",
            "Do NOT commit, push, or touch anything outside this worktree.",
            "",
            "## Approved spec",
            spec_markdown,
            "",
            "## Implementation plan",
        ]
        parts += [
            f"- {it.id}: {it.title} (AC: {', '.join(it.acceptance_refs) or '-'})"
            for it in plan.items
        ]
        if failure_context:
            parts += [
                "",
                "## Previous attempt failed — fix it",
                failure_context,
                "Fix the root cause. Do not weaken or delete tests to make them pass.",
            ]
        return "\n".join(parts)

    @staticmethod
    def _build_codebase_map(repo_path: str, max_entries: int = 200) -> str:
        root = Path(repo_path)
        lines = [f"# Codebase map — {root.name}", ""]
        count = 0
        for path in sorted(root.rglob("*")):
            if count >= max_entries:
                lines.append(f"... (truncated at {max_entries} entries)")
                break
            rel = path.relative_to(root)
            if any(part in _IGNORED_DIRS for part in rel.parts):
                continue
            depth = len(rel.parts) - 1
            if depth > 3:
                continue
            marker = "/" if path.is_dir() else ""
            lines.append(f"{'  ' * depth}- {rel.parts[-1]}{marker}")
            count += 1
        return "\n".join(lines)
