"""Architecture gate — enforce dependency rules bằng AST import scan.

Vi phạm docs/architecture/dependency-rules.md ⇒ test này đỏ.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "agentic_platform"

STDLIB = set(sys.stdlib_module_names)

FORBIDDEN_ANYWHERE_IN_DOMAIN = {
    "fastapi",
    "sqlalchemy",
    "pydantic",
    "pydantic_settings",
    "langchain",
    "langgraph",
    "deepagents",
    "anthropic",
    "mcp",
    "httpx",
    "alembic",
    "subprocess",
}

FORBIDDEN_IN_APPLICATION = {
    "fastapi",
    "sqlalchemy",
    "alembic",
    "langchain",
    "deepagents",
    "anthropic",
    "subprocess",
    "httpx",
}


def _imports_of(file: Path) -> set[str]:
    tree = ast.parse(file.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def _module_path(root: str, file: Path) -> str:
    return str(file.relative_to(SRC.parent))


def test_domain_imports_stdlib_only() -> None:
    violations: list[str] = []
    for file in (SRC / "domain").rglob("*.py"):
        for imp in _imports_of(file):
            if imp == "agentic_platform":
                continue  # kiểm tra riêng bên dưới
            if imp not in STDLIB or imp in FORBIDDEN_ANYWHERE_IN_DOMAIN:
                violations.append(f"{_module_path('domain', file)} imports {imp}")
    assert not violations, "Domain phải stdlib-only:\n" + "\n".join(violations)


def test_domain_does_not_import_other_layers() -> None:
    violations: list[str] = []
    for file in (SRC / "domain").rglob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                module = node.module
                if module.startswith("agentic_platform") and any(
                    layer in module for layer in (".application", ".adapters", ".infrastructure")
                ):
                    violations.append(f"{file.name} imports {module}")
    assert not violations, "Domain không được import layer ngoài:\n" + "\n".join(violations)


def test_application_does_not_import_frameworks_or_adapters() -> None:
    violations: list[str] = []
    for file in (SRC / "application").rglob("*.py"):
        for imp in _imports_of(file):
            if imp in FORBIDDEN_IN_APPLICATION:
                violations.append(f"{file.name} imports {imp}")
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith(
                    ("agentic_platform.adapters", "agentic_platform.infrastructure")
                )
            ):
                violations.append(f"{file.name} imports {node.module}")
    assert not violations, "Application chỉ được import domain:\n" + "\n".join(violations)
