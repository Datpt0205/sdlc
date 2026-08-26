"use client";

// Nhật ký hành động — mới nhất trên cùng, bấm dòng xem payload chi tiết.
// Chỉ hiển thị observable execution metadata (rule frontend.md).

import { useState } from "react";
import { eventClass, EVENT_LABELS } from "@/lib/eventLabels";
import { phaseLabel } from "@/lib/labels";
import type { RunEvent } from "@/lib/types";





function summarize(ev: RunEvent): string {
  const p = ev.payload;
  switch (ev.type) {
    case "run.phase_changed":
      return p.phase ? phaseLabel(String(p.phase)) : "";
    case "coding.tool_started":
    case "coding.tool_completed":
      return `${String(p.tool ?? "")} — ${String(p.summary ?? "")}`;
    case "coding.message":
      return String(p.text ?? "");
    case "filesystem.changed":
      return `${String(p.operation ?? "")} ${String(p.path ?? "")}`;
    case "git.worktree_created":
      return `${String(p.branch ?? "")} → ${String(p.worktree_path ?? "")}`;
    case "git.diff_updated":
      return `${(p.files as unknown[])?.length ?? 0} files, +${String(p.additions ?? 0)}/-${String(p.deletions ?? 0)}`;
    case "git.commit_completed":
      return `${String(p.sha ?? "").slice(0, 7)} trên ${String(p.branch ?? "")}`;
    case "test.completed":
    case "test.failed":
      return String(p.summary ?? "");
    case "review.completed":
      return `status: ${String(p.status ?? "")}`;
    case "approval.requested":
      return `${String(p.action ?? "")} — ${String(p.files ?? "?")} files, +${String(p.additions ?? 0)}/-${String(p.deletions ?? 0)}`;
    case "run.blocked":
      return String(p.reason ?? "");
    case "mcp.tool_started":
    case "mcp.tool_completed":
    case "mcp.tool_failed":
      return `${String(p.server ?? "")} ${String(p.error ?? p.artifact ?? p.url ?? "")}`;
    case "run.failed":
      return `${String(p.error_code ?? "")}: ${String(p.message ?? "")}`;
    case "coding.usage":
      return `turns: ${String(p.turns ?? "?")}, cost: ${String(p.cost_usd ?? "n/a")}`;
    case "plan.created":
      return `${(p.items as unknown[])?.length ?? 0} tasks`;
    default:
      return "";
  }
}

function EventRow({ ev }: { ev: RunEvent }) {
  const [open, setOpen] = useState(false);
  const time = ev.timestamp
    ? new Date(ev.timestamp).toLocaleTimeString("vi-VN")
    : "";
  return (
    <div
      className={`ev ${eventClass(ev.type)} ${open ? "open" : ""}`}
      onClick={() => setOpen(!open)}
    >
      <div className="head">
        <span className="name">{EVENT_LABELS[ev.type] ?? ev.type}</span>
        <span className="tag tool">{ev.type}</span>
        {ev.actor_id !== "control-plane" && (
          <span className="tag run">{ev.actor_id}</span>
        )}
        <span className="t">
          #{ev.sequence} · {time}
        </span>
      </div>
      <div className="sum">{summarize(ev)}</div>
      {open && <pre>{JSON.stringify(ev.payload, null, 1)}</pre>}
    </div>
  );
}

export function Timeline({ events }: { events: RunEvent[] }) {
  const reversed = [...events].reverse();
  return (
    <div className="timeline">
      {reversed.length === 0 && (
        <p className="muted">Chưa có event nào — đang chờ stream…</p>
      )}
      {reversed.map((ev) => (
        <EventRow key={ev.event_id} ev={ev} />
      ))}
    </div>
  );
}
