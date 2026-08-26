"""Filesystem workspace adapter — .local-data/runs/<run-id>/ (PLAN.md §18.2).

DB chỉ lưu metadata + path + hash; file content sống ở đây. Original spec
không bị sửa — run dùng copy + SHA-256 để audit/replay.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

from agentic_platform.application.errors import InvalidInputError
from agentic_platform.domain.execution.values import SpecReference

_SUBDIRS = ("inputs", "context", "plan", "findings", "artifacts", "logs", "diff")


class LocalRunWorkspace:
    def __init__(self, data_dir: str) -> None:
        self._data_dir = Path(data_dir)
        self._runs_dir = self._data_dir / "runs"

    def _run_dir(self, run_id: str) -> Path:
        return self._runs_dir / run_id

    def ingest_spec(self, run_id: str, spec_path: str) -> SpecReference:
        source = Path(spec_path)
        if not source.is_file():
            raise InvalidInputError(f"spec_path không tồn tại: {spec_path}")
        run_dir = self._run_dir(run_id)
        for sub in _SUBDIRS:
            (run_dir / sub).mkdir(parents=True, exist_ok=True)
        target = run_dir / "inputs" / "spec.md"
        shutil.copyfile(source, target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        (run_dir / "inputs" / "spec.sha256").write_text(digest, encoding="utf-8")
        return SpecReference(
            original_path=str(source.resolve()),
            artifact_path=str(target.resolve()),
            sha256=digest,
        )

    def read_spec(self, run_id: str) -> str:
        target = self._run_dir(run_id) / "inputs" / "spec.md"
        if not target.is_file():
            raise InvalidInputError(f"Run {run_id} chưa có spec artifact")
        return target.read_text(encoding="utf-8")

    def write_artifact(self, run_id: str, relative_path: str, content: str) -> str:
        target = self._artifact_target(run_id, relative_path)
        target.write_text(content, encoding="utf-8")
        return str(target)

    def copy_artifact(self, run_id: str, relative_path: str, source_path: str) -> str:
        """Copy file nhị phân (screenshot/trace) từ worktree vào run workspace."""
        source = Path(source_path)
        if not source.is_file():
            raise InvalidInputError(f"Artifact nguồn không tồn tại: {source_path}")
        target = self._artifact_target(run_id, relative_path)
        shutil.copyfile(source, target)
        return str(target)

    def write_archive(self, relative_path: str, content: str) -> str:
        """Archive retention — nằm ngoài thư mục run, cạnh runs/."""
        archive_dir = (self._data_dir / "archive").resolve()
        target = (archive_dir / relative_path).resolve()
        if archive_dir not in target.parents:
            raise InvalidInputError(f"Archive path ngoài thư mục archive: {relative_path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return str(target)

    def _artifact_target(self, run_id: str, relative_path: str) -> Path:
        run_dir = self._run_dir(run_id)
        target = (run_dir / relative_path).resolve()
        if run_dir.resolve() not in target.parents:
            raise InvalidInputError(f"Artifact path ngoài run workspace: {relative_path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target
