"""Parser cho canonical spec Markdown (PLAN.md §11.3).

Không invent DSL — chỉ trích title + acceptance criteria dạng `AC-xx`.
Spec không có AC nào ⇒ run bị BLOCKED ở input readiness gate (ADR-006).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_AC_RE = re.compile(r"^\s*[-*]\s*\**(AC-\d+)\**\s*[:.\-–]?\s*(.+?)\s*$", re.MULTILINE)
_TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)
_FIGMA_RE = re.compile(r"https://(?:www\.)?figma\.com/\S+")


@dataclass(frozen=True)
class AcceptanceCriterion:
    ref: str
    text: str


@dataclass(frozen=True)
class SpecDocument:
    title: str
    markdown: str
    acceptance: tuple[AcceptanceCriterion, ...]
    figma_urls: tuple[str, ...] = ()

    @property
    def is_implementation_ready(self) -> bool:
        return len(self.acceptance) > 0

    def missing_inputs(self) -> list[str]:
        missing: list[str] = []
        if not self.acceptance:
            missing.append("acceptance_criteria")
        return missing


def parse_spec(markdown: str) -> SpecDocument:
    title_m = _TITLE_RE.search(markdown)
    title = title_m.group(1) if title_m else "Untitled spec"
    acceptance = tuple(
        AcceptanceCriterion(ref=m.group(1), text=m.group(2)) for m in _AC_RE.finditer(markdown)
    )
    figma = tuple(_FIGMA_RE.findall(markdown))
    return SpecDocument(title=title, markdown=markdown, acceptance=acceptance, figma_urls=figma)
