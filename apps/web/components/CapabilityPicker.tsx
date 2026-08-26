"use client";

// Chọn skill / subagent / MCP cho run — bấm chip là xong, không phải gõ gì.
// Danh sách đọc từ .claude/ của control plane; thêm mới bằng upload .md/.zip.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Capability, CapabilitySelection } from "@/lib/types";

const GROUPS: { kind: Capability["kind"]; label: string }[] = [
  { kind: "skill", label: "Skills" },
  { kind: "agent", label: "Subagents" },
  { kind: "mcp_server", label: "MCP servers" },
];

const KEY_OF: Record<Capability["kind"], keyof CapabilitySelection> = {
  skill: "skills",
  agent: "agents",
  mcp_server: "mcp_servers",
};

function readAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Không đọc được file"));
    reader.onload = () => {
      const result = String(reader.result);
      resolve(result.slice(result.indexOf(",") + 1));
    };
    reader.readAsDataURL(file);
  });
}

export function CapabilityPicker({
  value,
  onChange,
}: {
  value: CapabilitySelection;
  onChange: (next: CapabilitySelection) => void;
}) {
  const qc = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const [uploadKind, setUploadKind] = useState<"skill" | "agent">("skill");

  const { data, error } = useQuery({
    queryKey: ["capabilities"],
    queryFn: api.listCapabilities,
  });

  const install = useMutation({
    mutationFn: async (file: File) =>
      api.installCapability({
        // .zip luôn là skill (agent chỉ là một file .md)
        kind: file.name.toLowerCase().endsWith(".zip") ? "skill" : uploadKind,
        filename: file.name,
        content_base64: await readAsBase64(file),
        overwrite: true,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["capabilities"] });
      if (fileInput.current) fileInput.current.value = "";
    },
  });

  const toggle = (cap: Capability) => {
    const key = KEY_OF[cap.kind];
    const current = value[key];
    onChange({
      ...value,
      [key]: current.includes(cap.name)
        ? current.filter((n) => n !== cap.name)
        : [...current, cap.name],
    });
  };

  const total =
    value.skills.length + value.agents.length + value.mcp_servers.length;

  return (
    <>
      {error && (
        <p className="muted">Không đọc được catalog: {(error as Error).message}</p>
      )}

      {GROUPS.map((group) => {
        const items = (data ?? []).filter((c) => c.kind === group.kind);
        if (items.length === 0) return null;
        return (
          <div key={group.kind} className="chip-group">
            <div className="glabel">{group.label}</div>
            <div className="chips">
              {items.map((cap) => {
                const on = value[KEY_OF[cap.kind]].includes(cap.name);
                const needsEnv = cap.requires_env.length > 0 && !cap.env_ready;
                return (
                  <button
                    key={`${cap.kind}:${cap.name}`}
                    type="button"
                    className={`chip${on ? " on" : ""}${needsEnv ? " warn-env" : ""}`}
                    title={
                      needsEnv
                        ? `Thiếu biến môi trường: ${cap.requires_env.join(", ")}`
                        : cap.description
                    }
                    onClick={() => toggle(cap)}
                  >
                    {cap.name}
                    {needsEnv && <span className="note">thiếu env</span>}
                  </button>
                );
              })}
            </div>
          </div>
        );
      })}

      <div className="uploadbar">
        <span className="muted">Thêm mới:</span>
        <select
          value={uploadKind}
          onChange={(e) => setUploadKind(e.target.value as "skill" | "agent")}
        >
          <option value="skill">Skill (.md / .zip)</option>
          <option value="agent">Subagent (.md)</option>
        </select>
        <span className="btn filebtn">
          Chọn file…
          <input
            ref={fileInput}
            type="file"
            accept=".md,.markdown,.zip"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) install.mutate(file);
            }}
          />
        </span>
        <span className="spacer" />
        {total > 0 && <span className="tag ok">{total} đã chọn</span>}
      </div>
      {install.isPending && <p className="hint">Đang cài…</p>}
      {install.error && (
        <p className="hint" style={{ color: "var(--err)" }}>
          {(install.error as Error).message}
        </p>
      )}
      {install.data && (
        <p className="hint">
          Đã thêm <code>{install.data.name}</code> — bấm chip để dùng cho run này.
        </p>
      )}
    </>
  );
}
