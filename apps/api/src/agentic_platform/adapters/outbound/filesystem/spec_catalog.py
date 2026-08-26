"""FilesystemSpecCatalog — liệt kê approved spec có sẵn để chọn trên UI.

Spec vẫn là external input contract (ADR-006/011): platform KHÔNG sinh spec, chỉ
đọc thư mục người dùng đã đặt spec vào và hiển thị tiêu đề + số acceptance
criteria để human chọn thay vì gõ đường dẫn.
"""

from __future__ import annotations

from pathlib import Path

from agentic_platform.application.dto import SpecSummary
from agentic_platform.application.spec.parser import parse_spec

_MAX_SPECS = 100


class FilesystemSpecCatalog:
    def __init__(self, specs_dir: str) -> None:
        self._specs_dir = Path(specs_dir)

    def list_specs(self) -> list[SpecSummary]:
        if not self._specs_dir.is_dir():
            return []
        found: list[SpecSummary] = []
        for path in sorted(self._specs_dir.rglob("*.md"))[:_MAX_SPECS]:
            try:
                doc = parse_spec(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
            found.append(
                SpecSummary(
                    path=str(path.resolve()),
                    filename=path.name,
                    title=doc.title or path.stem,
                    acceptance_count=len(doc.acceptance),
                    ready=bool(doc.acceptance),
                )
            )
        return found
