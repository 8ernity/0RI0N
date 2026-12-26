"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, History, Play, Plus, RefreshCw } from "lucide-react";
import { cpFetch } from "./cpFetch";

interface FindingRow {
  id: string;
  finding_type: string;
  title: string;
  description: string;
  branch: string;
  commit_sha: string | null;
  fixed_commit_sha: string | null;
  affected_files: string[];
  severity: string;
  classification: string;
  reproduction_command: string | null;
  evidence_ref: string | null;
  last_checked_commit_sha: string | null;
  last_checked_at: string | null;
  recurrence_count: number;
}

interface CheckRow {
  id: string;
  finding_id: string;
  commit_sha: string | null;
  trigger: string;
  command: string;
  tool_version: string | null;
  check_status: string;
  classification: string;
  explanation: string;
  exit_code: number | null;
  artifact_ref: string | null;
  executed_at: string | null;
}

function classColor(c: string): string {
  switch (c.toUpperCase()) {
    case "RESOLVED":
    case "NOT_REPRODUCED":
    case "PASS":
      return "#4CAF74";
    case "RECURRED":
    case "STILL_PRESENT":
    case "FAIL":
      return "#D96B6B";
    default:
      return "#D4A557";
  }
}

export function RegressionIntelligencePanel() {
  const [findings, setFindings] = useState<FindingRow[]>([]);
  const [checks, setChecks] = useState<CheckRow[]>([]);
  const [title, setTitle] = useState("");
  const [command, setCommand] = useState("pytest tests/unit/test_memory_service.py -q");
  const [files, setFiles] = useState("");
  const [findingType, setFindingType] = useState("fixed_bug");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await cpFetch<{ findings: FindingRow[]; checks: CheckRow[] }>("/regressions");
      setFindings(res.findings || []);
      setChecks(res.checks || []);
    } catch (err) {
      setMessage({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to load regression registry",
      });
    }
  }, []);

  useEffect(() => {
    const t = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(t);
  }, [load]);

  const handleRegister = async () => {
    if (!title.trim()) return;
    setBusy("register");
    setMessage(null);
    try {
      await cpFetch("/regressions", {
        method: "POST",
        body: JSON.stringify({
          title: title.trim(),
          finding_type: findingType,
          reproduction_command: command.trim() || null,
          affected_files: files
            .split(",")
            .map((f) => f.trim())
            .filter(Boolean),
          classification: "RESOLVED",
        }),
      });
      setTitle("");
      setFiles("");
      setMessage({ ok: true, text: "Historical finding registered for regression monitoring." });
      await load();
    } catch (err) {
      setMessage({ ok: false, text: err instanceof Error ? err.message : "Registration failed" });
    } finally {
      setBusy(null);
    }
  };

  const handleRecheck = async (finding: FindingRow) => {
    setBusy(`recheck-${finding.id}`);
    setMessage(null);
    try {
      const res = await cpFetch<{ check: CheckRow }>(`/regressions/${finding.id}/recheck`, {
        method: "POST",
        body: JSON.stringify({ command: finding.reproduction_command || undefined }),
      });
      setMessage({
        ok: res.check.check_status === "PASS",
        text: `${finding.title}: ${res.check.check_status} → ${res.check.classification}`,
      });
      await load();
    } catch (err) {
      setMessage({ ok: false, text: err instanceof Error ? err.message : "Recheck failed" });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-4">
      <div
        className="rounded-xl border p-4 space-y-3"
        style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <History className="h-4 w-4" style={{ color: "var(--orion-accent)" }} />
            Longitudinal Regression Intelligence
          </div>
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs cursor-pointer"
            style={{ borderColor: "var(--orion-border)" }}
          >
            <RefreshCw className="h-3 w-3" /> Refresh
          </button>
        </div>

        {message && (
          <div
            className="flex items-center gap-2 rounded-lg border p-2.5 text-xs"
            style={{
              borderColor: message.ok ? "rgba(76,175,116,0.4)" : "rgba(217,107,107,0.4)",
              color: message.ok ? "#4CAF74" : "#D96B6B",
            }}
          >
            {!message.ok && <AlertTriangle className="h-3.5 w-3.5 shrink-0" />}
            {message.text}
          </div>
        )}

        <div className="grid grid-cols-1 gap-2 md:grid-cols-4">
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Historical finding title..."
            className="rounded-lg border px-2.5 py-1.5 text-xs"
            style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
          />
          <select
            value={findingType}
            onChange={(e) => setFindingType(e.target.value)}
            className="rounded-lg border px-2.5 py-1.5 text-xs"
            style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
          >
            <option value="fixed_bug">Fixed Bug</option>
            <option value="security_vulnerability">Security Vulnerability</option>
            <option value="ci_failure">CI/CD Failure</option>
            <option value="dependency_vulnerability">Dependency Vulnerability</option>
            <option value="repeated_test_failure">Repeated Test Failure</option>
            <option value="rejected_fix">Rejected Fix</option>
          </select>
          <input
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            placeholder="Allowlisted verify command..."
            className="rounded-lg border px-2.5 py-1.5 font-mono text-[11px]"
            style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
          />
          <div className="flex gap-2">
            <input
              value={files}
              onChange={(e) => setFiles(e.target.value)}
              placeholder="Affected files (comma-sep)"
              className="flex-1 rounded-lg border px-2.5 py-1.5 text-xs"
              style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
            />
            <button
              type="button"
              onClick={() => void handleRegister()}
              disabled={busy !== null || !title.trim()}
              className="inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-semibold text-black cursor-pointer disabled:opacity-50"
              style={{ backgroundColor: "var(--orion-accent, #7ED957)" }}
            >
              <Plus className="h-3.5 w-3.5" /> Add
            </button>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div
          className="rounded-xl border p-4 space-y-2"
          style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
        >
          <div className="text-sm font-semibold">Historical Findings ({findings.length})</div>
          {findings.length === 0 ? (
            <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              No historical findings registered yet.
            </p>
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {findings.map((f) => (
                <div
                  key={f.id}
                  className="rounded-lg border p-2.5 text-xs space-y-1.5"
                  style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{f.title}</span>
                    <span
                      className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                      style={{ color: classColor(f.classification), border: `1px solid ${classColor(f.classification)}` }}
                    >
                      {f.classification}
                    </span>
                  </div>
                  <div className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                    {f.finding_type} · severity: {f.severity} · recurrences: {f.recurrence_count}
                  </div>
                  {f.reproduction_command && (
                    <div className="font-mono text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                      {f.reproduction_command}
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={() => void handleRecheck(f)}
                    disabled={busy !== null}
                    className="inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] cursor-pointer disabled:opacity-50"
                    style={{ borderColor: "var(--orion-border)" }}
                  >
                    <Play className="h-3 w-3" />
                    {busy === `recheck-${f.id}` ? "Checking..." : "Run Targeted Recheck"}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div
          className="rounded-xl border p-4 space-y-2"
          style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
        >
          <div className="text-sm font-semibold">Verification History ({checks.length})</div>
          {checks.length === 0 ? (
            <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              No targeted rechecks executed yet.
            </p>
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {checks.map((c) => (
                <div
                  key={c.id}
                  className="rounded-lg border p-2.5 text-xs space-y-1"
                  style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[10px] truncate">{c.command}</span>
                    <span className="text-[10px] font-semibold" style={{ color: classColor(c.check_status) }}>
                      {c.check_status} → {c.classification}
                    </span>
                  </div>
                  <div className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                    {c.explanation}
                  </div>
                  <div className="text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                    exit: {c.exit_code ?? "n/a"} · trigger: {c.trigger} · ref: {c.artifact_ref || "none"}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
