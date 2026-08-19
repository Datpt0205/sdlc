"use client";

// Review findings — structured contract PASS/WARNING/BLOCK per reviewer
// (Phase 3, ADR-012). Derive từ review.completed events, mới nhất per reviewer.

import { useMemo } from "react";
import type { RunEvent } from "@/lib/types";

interface Finding {
  severity: string;
  title: string;
  evidence: string[];
  recommended_action: string;
}

interface ReviewerResult {
  reviewer: string;
  status: string;
  summary: string;
  findings: Finding[];
  sequence: number;
}

const STATUS_TAG: Record<string, string> = {
  pass: "ok",
  warning: "warn",
  block: "err",
};

const SEV_TAG: Record<string, string> = {
  low: "run",
  medium: "warn",
  high: "err",
  critical: "err",
};

export function ReviewPanel({ events }: { events: RunEvent[] }) {
  const results = useMemo(() => {
    const latest = new Map<string, ReviewerResult>();
    for (const ev of events) {
      if (ev.type !== "review.completed") continue;
      const p = ev.payload as unknown as Omit<ReviewerResult, "sequence">;
      if (!p.reviewer) continue;
      latest.set(p.reviewer, { ...p, findings: p.findings ?? [], sequence: ev.sequence });
    }
    return [...latest.values()].sort((a, b) => a.reviewer.localeCompare(b.reviewer));
  }, [events]);

  if (results.length === 0) return null;

  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Review findings</h3>
      {results.map((r) => (
        <div key={r.reviewer} style={{ marginBottom: 10 }}>
          <div style={{ display: "flex", gap: 8, alignItems: "baseline" }}>
            <span className="tag tool">{r.reviewer}</span>
            <span className={`tag ${STATUS_TAG[r.status] ?? "run"}`}>
              {r.status.toUpperCase()}
            </span>
            <span className="muted" style={{ fontSize: "0.82em" }}>
              {r.summary}
            </span>
          </div>
          {r.findings.map((f, i) => (
            <div key={i} style={{ margin: "6px 0 0 8px", fontSize: "0.85em" }}>
              <span className={`tag ${SEV_TAG[f.severity] ?? "run"}`}>{f.severity}</span>{" "}
              {f.title}
              {f.evidence?.length > 0 && (
                <div className="muted" style={{ marginLeft: 8 }}>
                  {f.evidence.slice(0, 3).map((e, j) => (
                    <div key={j}>
                      <code>{e}</code>
                    </div>
                  ))}
                </div>
              )}
              {f.recommended_action && (
                <div className="muted" style={{ marginLeft: 8 }}>
                  → {f.recommended_action}
                </div>
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
