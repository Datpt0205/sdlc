"""FigmaRestContextAdapter — FigmaContextPort qua Figma REST API (P13).

figma-context-agent theo PLAN §7.1: đọc design context, normalize cô đọng
(context quarantine — không nhét cả Figma tree vào coding prompt), read-only.
Cần FIGMA_TOKEN; thiếu token → raise, pipeline emit warning và tiếp tục nếu
spec đủ thông tin (PLAN §36).
"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from agentic_platform.application.errors import ApplicationError

_TIMEOUT = 30.0
_MAX_NODES = 40


class FigmaUrlError(ApplicationError):
    code = "MCP_TOOL"


def parse_figma_url(url: str) -> tuple[str, str | None]:
    """→ (file_key, node_id|None) từ URL dạng figma.com/(file|design)/<key>/...?node-id=..."""
    m = re.search(r"figma\.com/(?:file|design|proto)/([A-Za-z0-9]+)", url)
    if not m:
        raise FigmaUrlError(f"Không phải Figma file URL: {url}")
    node_id = None
    qs = parse_qs(urlparse(url).query)
    if "node-id" in qs:
        node_id = qs["node-id"][0].replace("-", ":")
    return m.group(1), node_id


def normalize_figma_document(doc: dict[str, Any]) -> dict[str, Any]:
    """Rút gọn Figma node tree → frames/components/texts tối đa _MAX_NODES."""
    nodes: list[dict[str, Any]] = []

    def visit(node: dict[str, Any], depth: int) -> None:
        if len(nodes) >= _MAX_NODES or depth > 4:
            return
        ntype = node.get("type", "")
        if ntype in {"FRAME", "COMPONENT", "COMPONENT_SET", "INSTANCE", "TEXT"}:
            entry: dict[str, Any] = {"type": ntype, "name": node.get("name", "")}
            if ntype == "TEXT" and node.get("characters"):
                entry["text"] = str(node["characters"])[:120]
            box = node.get("absoluteBoundingBox") or {}
            if box:
                entry["size"] = [round(box.get("width", 0)), round(box.get("height", 0))]
            nodes.append(entry)
        for child in node.get("children", []) or []:
            visit(child, depth + 1)

    visit(doc, 0)
    return {"nodes": nodes, "truncated": len(nodes) >= _MAX_NODES}


class FigmaRestContextAdapter:
    def __init__(self, token: str | None = None, base_url: str = "https://api.figma.com") -> None:
        self._token = token or os.environ.get("FIGMA_TOKEN")
        self._base_url = base_url.rstrip("/")

    async def fetch_context(self, figma_url: str) -> dict:
        if not self._token:
            raise ApplicationError(
                "Thiếu FIGMA_TOKEN — thêm vào apps/api/.env hoặc bỏ figma_url khỏi run"
            )
        file_key, node_id = parse_figma_url(figma_url)
        path = f"/v1/files/{file_key}"
        params: dict[str, str] = {"depth": "3"}
        if node_id:
            path = f"/v1/files/{file_key}/nodes"
            params = {"ids": node_id, "depth": "3"}
        async with httpx.AsyncClient(
            base_url=self._base_url,
            headers={"X-Figma-Token": self._token},
            timeout=_TIMEOUT,
        ) as client:
            try:
                resp = await client.get(path, params=params)
            except httpx.HTTPError as exc:
                raise ApplicationError(f"Figma API lỗi mạng: {exc}") from exc
        if resp.status_code >= 400:
            raise ApplicationError(f"Figma API {resp.status_code}: {resp.text[:200]}")
        data = resp.json()

        if node_id:
            nodes_map = data.get("nodes", {})
            first: dict[str, Any] = next(iter(nodes_map.values()), {})
            document = first.get("document", {})
            name = data.get("name", "")
        else:
            document = data.get("document", {})
            name = data.get("name", "")
        return {
            "source": figma_url,
            "file_key": file_key,
            "file_name": name,
            "node_id": node_id,
            **normalize_figma_document(document),
        }
