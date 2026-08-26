"""ClaudeDirCapabilityCatalog — catalog skill/subagent/MCP từ thư mục `.claude/`.

Đọc đúng layout Claude Code đã dùng, nên skill thêm cho run cũng là skill dùng
được trong IDE — một nguồn sự thật, không nhân bản:

    .claude/skills/<name>/SKILL.md     (frontmatter: name, description)
    .claude/agents/<name>.md           (frontmatter: name, description, tools)
    .mcp.json                          ({"mcpServers": {...}})

Materialize cho một run = dựng **plugin dir** trong run workspace rồi truyền
`--plugin-dir`. Không bao giờ chép skill vào worktree: worktree là cây git thật,
file lạ ở đó sẽ lọt vào diff → commit → PR.

Secret: file MCP giữ nguyên dạng `${ENV_VAR}` để Claude Code tự expand từ process
env. Adapter chỉ báo TÊN biến còn thiếu, không bao giờ đọc/ghi giá trị (ADR-009).
"""

from __future__ import annotations

import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from agentic_platform.application.dto import (
    CapabilityBundle,
    CapabilityInfo,
    CapabilitySelection,
)
from agentic_platform.application.errors import InvalidInputError

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,49}$")
_ENV_REF_RE = re.compile(r"\$\{([A-Z_][A-Z0-9_]*)\}")
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)

MAX_UPLOAD_BYTES = 1_000_000
MAX_ZIP_MEMBERS = 200
MAX_ZIP_UNCOMPRESSED = 5_000_000

KIND_SKILL = "skill"
KIND_AGENT = "agent"
KIND_MCP = "mcp_server"


@dataclass(frozen=True)
class _Frontmatter:
    name: str
    description: str


def parse_frontmatter(text: str) -> _Frontmatter | None:
    """YAML frontmatter tối giản — chỉ cần name + description (không cần PyYAML)."""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return None
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line or line.startswith((" ", "\t", "#")):
            continue
        key, _, value = line.partition(":")
        fields[key.strip().lower()] = value.strip().strip("\"'")
    name = fields.get("name", "")
    if not name:
        return None
    return _Frontmatter(name=name, description=fields.get("description", ""))


def validate_capability_name(name: str) -> str:
    """kebab-case, không path separator — chặn `../` và tên rác."""
    candidate = name.strip()
    if not _NAME_RE.match(candidate):
        raise InvalidInputError(
            f"Tên capability không hợp lệ: {name!r} — dùng kebab-case a-z0-9- (tối đa 50 ký tự)"
        )
    return candidate


class ClaudeDirCapabilityCatalog:
    def __init__(self, claude_dir: str, mcp_config_path: str, runs_dir: str) -> None:
        self._claude_dir = Path(claude_dir)
        self._mcp_config_path = Path(mcp_config_path)
        self._runs_dir = Path(runs_dir)

    # ── CapabilityCatalogPort ────────────────────────────────────────

    def list_all(self) -> list[CapabilityInfo]:
        return [*self._list_skills(), *self._list_agents(), *self._list_mcp_servers()]

    def validate(self, selection: CapabilitySelection) -> None:
        available = {(c.kind, c.name) for c in self.list_all()}
        missing = [
            f"{kind}:{name}"
            for kind, names in (
                (KIND_SKILL, selection.skills),
                (KIND_AGENT, selection.agents),
                (KIND_MCP, selection.mcp_servers),
            )
            for name in names
            if (kind, validate_capability_name(name)) not in available
        ]
        if missing:
            raise InvalidInputError("Capability không có trong catalog: " + ", ".join(missing))

    def build_bundle(self, run_id: str, selection: CapabilitySelection) -> CapabilityBundle:
        if selection.is_empty:
            return CapabilityBundle()
        self.validate(selection)
        root = self._runs_dir / run_id / "capabilities"
        if root.exists():
            shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True, exist_ok=True)

        plugin_dir = self._build_plugin(root, run_id, selection)
        mcp_path, missing_env = self._build_mcp_config(root, selection)
        return CapabilityBundle(
            plugin_dir=str(plugin_dir) if plugin_dir else None,
            mcp_config_path=str(mcp_path) if mcp_path else None,
            skills=tuple(selection.skills),
            agents=tuple(selection.agents),
            mcp_servers=tuple(selection.mcp_servers),
            missing_env=missing_env,
        )

    # ── CapabilityInstallerPort ──────────────────────────────────────

    def install(self, kind: str, filename: str, content: bytes, overwrite: bool) -> CapabilityInfo:
        if kind not in (KIND_SKILL, KIND_AGENT):
            raise InvalidInputError(f"Chỉ cài được skill hoặc agent, không phải: {kind}")
        if len(content) > MAX_UPLOAD_BYTES:
            raise InvalidInputError(
                f"File quá lớn ({len(content)} bytes) — tối đa {MAX_UPLOAD_BYTES}"
            )
        suffix = Path(filename).suffix.lower()
        if suffix == ".zip":
            if kind != KIND_SKILL:
                raise InvalidInputError("Chỉ skill mới nhận .zip; agent dùng một file .md")
            return self._install_skill_zip(content, overwrite)
        if suffix in (".md", ".markdown"):
            return self._install_markdown(kind, content, overwrite)
        raise InvalidInputError(f"Chỉ nhận .md hoặc .zip, không phải: {filename}")

    # ── internals: đọc catalog ───────────────────────────────────────

    def _list_skills(self) -> list[CapabilityInfo]:
        skills_dir = self._claude_dir / "skills"
        if not skills_dir.is_dir():
            return []
        found: list[CapabilityInfo] = []
        for entry in sorted(skills_dir.iterdir()):
            skill_file = entry / "SKILL.md"
            if not entry.is_dir() or not skill_file.is_file():
                continue
            meta = parse_frontmatter(skill_file.read_text(encoding="utf-8"))
            found.append(
                CapabilityInfo(
                    kind=KIND_SKILL,
                    name=meta.name if meta else entry.name,
                    description=meta.description if meta else "",
                    source_path=str(entry),
                )
            )
        return found

    def _list_agents(self) -> list[CapabilityInfo]:
        agents_dir = self._claude_dir / "agents"
        if not agents_dir.is_dir():
            return []
        found: list[CapabilityInfo] = []
        for entry in sorted(agents_dir.glob("*.md")):
            meta = parse_frontmatter(entry.read_text(encoding="utf-8"))
            found.append(
                CapabilityInfo(
                    kind=KIND_AGENT,
                    name=meta.name if meta else entry.stem,
                    description=meta.description if meta else "",
                    source_path=str(entry),
                )
            )
        return found

    def _list_mcp_servers(self) -> list[CapabilityInfo]:
        servers = self._read_mcp_servers()
        return [
            CapabilityInfo(
                kind=KIND_MCP,
                name=name,
                description=str(config.get("url") or config.get("command") or ""),
                requires_env=_env_refs(config),
                source_path=str(self._mcp_config_path),
            )
            for name, config in servers.items()
        ]

    def _read_mcp_servers(self) -> dict[str, dict]:
        if not self._mcp_config_path.is_file():
            return {}
        try:
            data = json.loads(self._mcp_config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise InvalidInputError(f"Không đọc được {self._mcp_config_path}: {exc}") from exc
        servers = data.get("mcpServers")
        return servers if isinstance(servers, dict) else {}

    # ── internals: materialize ───────────────────────────────────────

    def _build_plugin(self, root: Path, run_id: str, selection: CapabilitySelection) -> Path | None:
        if not selection.skills and not selection.agents:
            return None
        plugin_dir = root / "plugin"
        (plugin_dir / ".claude-plugin").mkdir(parents=True, exist_ok=True)
        (plugin_dir / ".claude-plugin" / "plugin.json").write_text(
            json.dumps(
                {
                    "name": f"agentic-run-{run_id[:8]}",
                    "description": "Capability bundle do control plane dựng cho run này",
                    "version": "0.1.0",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        for name in selection.skills:
            source = self._skill_dir(name)
            shutil.copytree(source, plugin_dir / "skills" / source.name, dirs_exist_ok=True)
        for name in selection.agents:
            source = self._agent_file(name)
            target = plugin_dir / "agents"
            target.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target / source.name)
        return plugin_dir

    def _build_mcp_config(
        self, root: Path, selection: CapabilitySelection
    ) -> tuple[Path | None, tuple[str, ...]]:
        if not selection.mcp_servers:
            return None, ()
        servers = self._read_mcp_servers()
        chosen = {name: servers[name] for name in selection.mcp_servers if name in servers}
        target = root / "mcp-config.json"
        target.write_text(
            json.dumps({"mcpServers": chosen}, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        missing = sorted({env for config in chosen.values() for env in _env_refs(config)})
        return target, tuple(missing)

    def _skill_dir(self, name: str) -> Path:
        for info in self._list_skills():
            if info.name == name:
                return Path(info.source_path)
        raise InvalidInputError(f"Skill không có trong catalog: {name}")

    def _agent_file(self, name: str) -> Path:
        for info in self._list_agents():
            if info.name == name:
                return Path(info.source_path)
        raise InvalidInputError(f"Subagent không có trong catalog: {name}")

    # ── internals: install ───────────────────────────────────────────

    def _install_markdown(self, kind: str, content: bytes, overwrite: bool) -> CapabilityInfo:
        text = _decode(content)
        meta = parse_frontmatter(text)
        if meta is None:
            raise InvalidInputError(
                "File thiếu YAML frontmatter `---` với ít nhất `name:` và `description:`"
            )
        if not meta.description:
            raise InvalidInputError("Frontmatter thiếu `description:` — UI cần mô tả để chọn")
        name = validate_capability_name(meta.name)

        if kind == KIND_AGENT:
            target = self._claude_dir / "agents" / f"{name}.md"
        else:
            target = self._claude_dir / "skills" / name / "SKILL.md"
        if target.exists() and not overwrite:
            raise InvalidInputError(f"{kind} `{name}` đã có — tick ghi đè nếu muốn thay")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return CapabilityInfo(
            kind=kind, name=name, description=meta.description, source_path=str(target.parent)
        )

    def _install_skill_zip(self, content: bytes, overwrite: bool) -> CapabilityInfo:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            members = [m for m in archive.infolist() if not m.is_dir()]
            if len(members) > MAX_ZIP_MEMBERS:
                raise InvalidInputError(f"Zip quá nhiều file (>{MAX_ZIP_MEMBERS})")
            total = sum(m.file_size for m in members)
            if total > MAX_ZIP_UNCOMPRESSED:
                raise InvalidInputError(
                    f"Nội dung giải nén quá lớn ({total} bytes) — tối đa {MAX_ZIP_UNCOMPRESSED}"
                )
            relatives = {m.filename: _safe_member_path(m.filename) for m in members}
            skill_md = next(
                (rel for rel in relatives.values() if rel.name.upper() == "SKILL.MD"), None
            )
            if skill_md is None:
                raise InvalidInputError("Zip phải chứa một file SKILL.md")
            base = skill_md.parent

            meta = parse_frontmatter(_decode(archive.read(_original_of(relatives, skill_md))))
            if meta is None or not meta.description:
                raise InvalidInputError("SKILL.md thiếu frontmatter `name:` + `description:`")
            name = validate_capability_name(meta.name)

            target_root = self._claude_dir / "skills" / name
            if target_root.exists() and not overwrite:
                raise InvalidInputError(f"skill `{name}` đã có — tick ghi đè nếu muốn thay")
            if target_root.exists():
                shutil.rmtree(target_root)

            for original, rel in relatives.items():
                try:
                    inner = rel.relative_to(base)
                except ValueError:
                    continue  # file ngoài thư mục skill — bỏ qua
                destination = target_root / inner
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(archive.read(original))

        return CapabilityInfo(
            kind=KIND_SKILL,
            name=name,
            description=meta.description,
            source_path=str(target_root),
        )


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InvalidInputError("File phải là text UTF-8") from exc


def _safe_member_path(member: str) -> Path:
    """Chặn zip-slip: tuyệt đối, `..`, hoặc ổ đĩa Windows."""
    normalized = member.replace("\\", "/")
    path = Path(normalized)
    if path.is_absolute() or path.drive or any(part == ".." for part in path.parts):
        raise InvalidInputError(f"Đường dẫn trong zip không hợp lệ: {member}")
    return path


def _original_of(relatives: dict[str, Path], target: Path) -> str:
    for original, rel in relatives.items():
        if rel == target:
            return original
    raise InvalidInputError("Không đọc được SKILL.md trong zip")


def _env_refs(config: dict) -> tuple[str, ...]:
    """Tên biến môi trường mà server MCP tham chiếu — chỉ TÊN, không giá trị."""
    return tuple(sorted(set(_ENV_REF_RE.findall(json.dumps(config, ensure_ascii=False)))))
