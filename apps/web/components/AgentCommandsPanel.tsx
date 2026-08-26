"use client";

// Lệnh Bash mà chính coding agent đã chạy (test/lint/build…) — khác với gate
// verification do platform tự chạy. Dữ liệu từ event thật, không suy đoán:
// coding.tool_started (tool=Bash) ghép với coding.tool_completed qua tool_use_id.

import { useMemo } from "react";
import type { RunEvent } from "@/lib/types";

type Command = { id: string; text: string; status: "ok" | "err" | "running" };

function extractCommands(events: RunEvent[]): Command[] {
  const done = new Map<string, string>();
  for (const e of events) {
    if (e.type === "coding.tool_completed" && e.payload.tool_use_id) {
      done.set(String(e.payload.tool_use_id), String(e.payload.status ?? "ok"));
    }
  }
  return events
    .filter((e) => e.type === "coding.tool_started" && e.payload.tool === "Bash")
    .map((e) => {
      const id = String(e.payload.tool_use_id ?? e.event_id);
      const status = done.get(id);
      return {
        id,
        text: String(e.payload.summary ?? "").trim() || "(không rõ lệnh)",
        status: status === undefined ? "running" : status === "err" ? "err" : "ok",
      } as Command;
    });
}

export function AgentCommandsPanel({ events }: { events: RunEvent[] }) {
  const commands = useMemo(() => extractCommands(events), [events]);
  const failed = commands.filter((c) => c.status === "err").length;

  return (
    <div className="card">
      <div className="section-head">
        <h3 style={{ margin: 0 }}>Lệnh agent đã chạy</h3>
        <span className="muted">
          {commands.length === 0
            ? "chưa có"
            : `${commands.length} lệnh${failed ? ` · ${failed} lỗi` : ""}`}
        </span>
      </div>
      {commands.length === 0 && (
        <p className="muted">
          Agent chưa chạy lệnh nào. Việc chạy tests của <b>gate verification</b> do
          platform thực hiện riêng — xem mục Kết quả bàn giao.
        </p>
      )}
      {commands.map((c) => (
        <div key={c.id} className="cmd-row">
          <span
            className={`tag ${c.status === "err" ? "err" : c.status === "ok" ? "ok" : "run"}`}
          >
            {c.status === "err" ? "lỗi" : c.status === "ok" ? "ok" : "…"}
          </span>
          <code title={c.text}>{c.text}</code>
        </div>
      ))}
    </div>
  );
}
