"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Database, RefreshCw, ShieldCheck } from "lucide-react";
import { cpFetch } from "./cpFetch";

interface MemoryItem {
  id: string;
  title: string;
  event_type: string;
  repo_id: string | null;
  space_id: string;
  status: string;
  agent_source: string;
  verification_status: string;
  superseded: boolean;
  summary: string;
  created_at: string | null;
}

interface MemorySummary {
  workspace_id: string;
  scope_enforced: string;
  personal_memory_fallback: boolean;
  connected_spaces: Array<{ space_id: string; repo_id: string | null; enabled: boolean }>;
  counts: {
    total: number;
    investigations: number;
    failed_approaches: number;
    verified_solutions: number;
  };
  investigations: MemoryItem[];
  failed_approaches: MemoryItem[];
  verified_solutions: MemoryItem[];
}

function MemoryList({ title, items, empty }: { title: string; items: MemoryItem[]; empty: string }) {
  return (
    <div
      className="rounded-xl border p-4 space-y-2"
      style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
    >
      <div className="text-sm font-semibold">
        {title} ({items.length})
      </div>
      {items.length === 0 ? (
        <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
          {empty}
        </p>
      ) : (
        <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
          {items.map((item) => (
            <div
              key={item.id}
              className="rounded-lg border p-2.5 text-xs space-y-1"
              style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">{item.title}</span>
                <div className="flex items-center gap-1.5">
                  <span
                    className="rounded-full px-2 py-0.5 text-[10px]"
                    style={{
                      color: item.verification_status === "verified" ? "#4CAF74" : "#D4A557",
                      backgroundColor:
                        item.verification_status === "verified"
                          ? "rgba(76,175,116,0.14)"
                          : "rgba(212,165,87,0.14)",
                    }}
                  >
                    {item.verification_status}
                  </span>
                  <span className="text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                    {item.agent_source}
                  </span>
                </div>
              </div>
              <p className="text-[11px] whitespace-pre-wrap" style={{ color: "var(--orion-text-secondary)" }}>
                {item.summary}
              </p>
              {item.superseded && (
                <div className="text-[10px] text-[#D4A557]">Superseded by newer verified memory</div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function SharedMemoryPanel() {
  const [data, setData] = useState<MemorySummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await cpFetch<MemorySummary>("/memory/summary");
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load shared memory");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const t = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(t);
  }, [load]);

  return (
    <div className="space-y-4">
      <div
        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4"
        style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
      >
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Database className="h-4 w-4" style={{ color: "var(--orion-accent)" }} />
            Geniffy Cross-Agent Engineering Memory
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
            <span className="inline-flex items-center gap-1 text-[#4CAF74]">
              <ShieldCheck className="h-3.5 w-3.5" />
              Scope enforced: {data?.scope_enforced || "repository"}
            </span>
            <span className="inline-flex items-center gap-1">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Personal fallback: {data?.personal_memory_fallback ? "ENABLED" : "DISABLED"}
            </span>
            <span>Spaces: {data?.connected_spaces.length ?? 0}</span>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
          style={{ borderColor: "var(--orion-border)" }}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-400">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <MemoryList
          title="Verified Solutions"
          items={data?.verified_solutions || []}
          empty="No verified solutions saved yet."
        />
        <MemoryList
          title="Saved Investigations"
          items={data?.investigations || []}
          empty="No hypothesis/investigation entries yet."
        />
        <MemoryList
          title="Failed Approaches"
          items={data?.failed_approaches || []}
          empty="No failed approaches recorded yet."
        />
      </div>
    </div>
  );
}
