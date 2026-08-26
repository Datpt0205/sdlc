"use client";

// Artifacts của run (PLAN.md §18.1/§26) — DB giữ metadata, file nằm trong
// run workspace trên máy. UI chỉ hiển thị đường dẫn thật, không đoán.

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

const KIND_LABEL: Record<string, string> = {
  codebase_map: "Codebase map",
  github_context: "GitHub context",
  figma_context: "Figma context",
  review_findings: "Review findings",
  browser_evidence: "Browser evidence",
};

function fmtSize(bytes: number): string {
  if (bytes <= 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function ArtifactsPanel({ runId }: { runId: string }) {
  const { data } = useQuery({
    queryKey: ["artifacts", runId],
    queryFn: () => api.getArtifacts(runId),
    refetchInterval: 8000,
  });

  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>Artifacts</h3>
      {(!data || data.length === 0) && (
        <p className="muted">Chưa có artifact nào.</p>
      )}
      {data?.map((a) => (
        <div key={a.relative_path} className="kv" title={a.path}>
          <span className="k">{KIND_LABEL[a.kind] ?? a.kind}</span>
          <span className="v">
            <code>{a.relative_path}</code>{" "}
            <span className="muted">{fmtSize(a.size_bytes)}</span>
          </span>
        </div>
      ))}
    </div>
  );
}
