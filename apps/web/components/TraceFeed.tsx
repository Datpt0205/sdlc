"use client";

// Trace xuyên run cho dashboard — event thật từ run_events, mới nhất trên cùng.
// Bấm một dòng để nhảy vào cockpit của run đó.

import { useRouter } from "next/navigation";
import { eventClass, eventLabel, eventSummary } from "@/lib/eventLabels";
import type { RecentEvent } from "@/lib/types";

function fmtClock(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}

export function TraceFeed({ events }: { events: RecentEvent[] }) {
  const router = useRouter();

  if (events.length === 0) {
    return <p className="muted">Chưa có hoạt động nào.</p>;
  }

  return (
    <div className="timeline" style={{ maxHeight: 520 }}>
      {events.map((e) => {
        const summary = eventSummary(e.type, e.payload);
        return (
          <div
            key={`${e.run_id}-${e.sequence}`}
            className={`ev ${eventClass(e.type)}`}
            onClick={() => router.push(`/runs/${e.run_id}`)}
          >
            <div className="head">
              <span className="name">{eventLabel(e.type)}</span>
              <span className="tag tool">
                {e.run_title ?? e.run_id.slice(0, 8)}
              </span>
              <span className="t">{fmtClock(e.timestamp)}</span>
            </div>
            {summary && <div className="sum">{summary}</div>}
          </div>
        );
      })}
    </div>
  );
}
