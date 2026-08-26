"use client";

// SSE reducer — nối /api/runs/{id}/events (replay + live), tự reconnect với ?after
// để refresh/reconnect không mất timeline (PLAN.md §27).

import { useEffect, useRef, useState } from "react";
import { eventStreamUrl } from "./api";
import type { RunEvent } from "./types";

// Backend đặt `event: <type>` nên phải addEventListener theo từng type.
const KNOWN_TYPES = [
  "run.created", "run.started", "run.phase_changed", "run.completed",
  "run.failed", "run.blocked", "run.cancelled",
  "plan.created", "plan.updated", "plan.item_started", "plan.item_completed",
  "subagent.started", "subagent.completed",
  "tool.started", "tool.completed", "tool.failed",
  "artifact.created", "filesystem.changed",
  "mcp.connected", "mcp.tool_started", "mcp.tool_completed", "mcp.tool_failed",
  "coding.session_started", "coding.message", "coding.tool_started",
  "coding.tool_completed", "coding.subagent_started", "coding.subagent_completed",
  "coding.retry", "coding.usage", "coding.session_completed",
  "git.worktree_created", "git.diff_updated", "git.commit_requested",
  "git.commit_completed", "git.push_requested", "git.push_completed",
  "github.pr_requested", "github.pr_created",
  "capabilities.attached", "budget.exceeded",
  "test.started", "test.completed", "test.failed",
  "review.started", "review.completed",
  "approval.requested", "approval.approved", "approval.rejected",
  "error.raised",
];

// Event types mà khi thấy thì snapshot (run detail) đã cũ → refetch.
const SNAPSHOT_TRIGGERS = new Set([
  "run.phase_changed", "run.blocked", "run.failed", "run.completed",
  "run.cancelled", "plan.created", "plan.updated", "approval.requested",
  "approval.approved", "approval.rejected", "test.completed", "test.failed",
  "git.commit_completed", "git.diff_updated", "git.push_completed",
  "github.pr_created", "budget.exceeded",
]);

export function useRunEvents(
  runId: string | null,
  onSnapshotStale: () => void,
): RunEvent[] {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const lastSeq = useRef(0);
  const staleCb = useRef(onSnapshotStale);
  staleCb.current = onSnapshotStale;

  useEffect(() => {
    if (!runId) return;
    lastSeq.current = 0;
    setEvents([]);
    let source: EventSource | null = null;
    let closed = false;

    const handle = (msg: MessageEvent<string>) => {
      try {
        const ev = JSON.parse(msg.data) as RunEvent;
        if (ev.sequence <= lastSeq.current) return;
        lastSeq.current = ev.sequence;
        setEvents((prev) => [...prev, ev]);
        if (SNAPSHOT_TRIGGERS.has(ev.type)) staleCb.current();
      } catch {
        // bỏ qua frame hỏng
      }
    };

    const connect = () => {
      if (closed) return;
      source = new EventSource(eventStreamUrl(runId, lastSeq.current));
      for (const t of KNOWN_TYPES) {
        source.addEventListener(t, handle as EventListener);
      }
      source.onerror = () => {
        source?.close();
        if (!closed) setTimeout(connect, 1500);
      };
    };
    connect();

    return () => {
      closed = true;
      source?.close();
    };
  }, [runId]);

  return events;
}
