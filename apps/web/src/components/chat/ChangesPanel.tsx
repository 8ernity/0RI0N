"use client";
import React, { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Copy,
  FileDiff,
  FileMinus2,
  FilePlus2,
  FileText,
  GitBranch,
  GitCompare,
  Info,
  Loader2,
  Maximize2,
  Minimize2,
  RefreshCw,
  X,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { isLargeDiff, parsePatch, splitPath } from "../../lib/diff";
import type { DiffLineKind } from "../../lib/diff";
import { applyEmphasis, highlightLine } from "../../lib/highlight";
import type { ChangedFile, SessionChanges } from "../../types/contracts";
import { ErrorBoundary } from "../common/ErrorBoundary";

const MAX_RENDERED_LINES = 2500;
const WIDTH_KEY = "orion.changesPanelWidth";
const DEFAULT_WIDTH = 580;
const MIN_WIDTH = 340;
const MAX_WIDTH = 1400;
const MINUS = "\u2212";

const GREEN = "#3DDC84";
const RED = "#FF4D4D";

// Bright bar at the left edge, tinted number column, tinted row, stronger tint on the words that changed.
const ROW_STYLE: Record<DiffLineKind, { row: string; num: string; bar: string; numColor: string; word: string }> = {
  add: { row: "rgba(61, 220, 132, 0.12)", num: "rgba(61, 220, 132, 0.18)", bar: "#2FD16F", numColor: GREEN, word: "rgba(61, 220, 132, 0.34)" },
  del: { row: "rgba(255, 77, 77, 0.13)", num: "rgba(255, 77, 77, 0.20)", bar: "#FF3B3B", numColor: RED, word: "rgba(255, 77, 77, 0.36)" },
  hunk: { row: "rgba(120, 140, 190, 0.10)", num: "rgba(120, 140, 190, 0.14)", bar: "transparent", numColor: "var(--orion-text-secondary)", word: "transparent" },
  context: { row: "transparent", num: "transparent", bar: "transparent", numColor: "var(--orion-text-secondary)", word: "transparent" },
  note: { row: "transparent", num: "transparent", bar: "transparent", numColor: "var(--orion-text-secondary)", word: "transparent" },
};

function readStoredWidth(): number {
  try {
    const stored = Number(window.localStorage.getItem(WIDTH_KEY));
    if (Number.isFinite(stored) && stored >= MIN_WIDTH) return Math.min(stored, MAX_WIDTH);
  } catch {
    // Storage can be blocked; the default width is fine.
  }
  return DEFAULT_WIDTH;
}

interface ChangesPanelProps {
  sessionId: string;
  /** Changes whenever the conversation changes, so an open panel reloads. */
  refreshKey: string;
  /** Opens this file first (set when the user clicks an edited file in the chat). */
  focusPath?: string | null;
  /** Changes on every request to show `focusPath`, so asking twice for the same file works. */
  focusToken?: number;
  onClose: () => void;
}

function Counts({ additions, deletions, size = 12 }: { additions: number; deletions: number; size?: number }) {
  return (
    <span className="inline-flex items-center gap-1.5 font-mono tabular-nums" style={{ fontSize: size }}>
      <span style={{ color: GREEN }}>+{additions}</span>
      <span style={{ color: RED }}>
        {MINUS}
        {deletions}
      </span>
    </span>
  );
}

function FileIcon({ file }: { file: ChangedFile }) {
  const common = "h-3.5 w-3.5 shrink-0";
  if (file.status === "added") return <FilePlus2 className={common} style={{ color: "#4CAF74" }} />;
  if (file.status === "deleted") return <FileMinus2 className={common} style={{ color: "#D96B6B" }} />;
  return <FileText className={common} style={{ color: "var(--orion-text-secondary)" }} />;
}

function statusLabel(file: ChangedFile): string | null {
  if (file.status === "added") return "New";
  if (file.status === "deleted") return "Deleted";
  if (file.status === "renamed") return `Renamed from ${file.old_path ?? "?"}`;
  return null;
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="mx-3 mt-1 mb-3 flex items-start gap-2.5 rounded-2xl border px-4 py-3 text-[12.5px]"
      style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
    >
      <Info className="mt-0.5 h-4 w-4 shrink-0" style={{ color: "#6FA8F0" }} />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

function DiffBody({ file }: { file: ChangedFile }) {
  const [showAll, setShowAll] = useState(false);
  if (file.binary) {
    return (
      <div className="px-4 py-6 text-[12.5px]" style={{ color: "var(--orion-text-secondary)" }}>
        Binary file changed. No text diff to show.
      </div>
    );
  }
  const lines = parsePatch(file.patch);
  if (lines.length === 0) {
    return (
      <div className="px-4 py-6 text-[12.5px]" style={{ color: "var(--orion-text-secondary)" }}>
        {file.status === "renamed" ? "Renamed without content changes." : "No line changes (for example a permission change)."}
      </div>
    );
  }
  const visible = showAll ? lines : lines.slice(0, MAX_RENDERED_LINES);
  return (
    <div className="overflow-x-auto select-text" role="table" aria-label={`Diff of ${file.path}`}>
      <div className="w-max min-w-full font-mono text-[12px] leading-[1.6]">
        {visible.map((line, index) => {
          const style = ROW_STYLE[line.kind];
          const number = line.kind === "del" ? line.oldNo : line.newNo;
          const plain = line.kind === "hunk" || line.kind === "note";
          return (
            <div
              key={index}
              role="row"
              className="grid"
              style={{ gridTemplateColumns: "4px 48px 1fr", backgroundColor: style.row }}
            >
              <span style={{ backgroundColor: style.bar }} />
              <span
                className="select-none pr-2.5 text-right"
                style={{ backgroundColor: style.num, color: style.numColor }}
              >
                {number ?? ""}
              </span>
              <span
                className="whitespace-pre pl-3 pr-6"
                style={{ color: plain ? "var(--orion-text-secondary)" : "var(--orion-text)" }}
              >
                {plain
                  ? line.text || " "
                  : line.text
                    ? applyEmphasis(highlightLine(line.text, file.path), line.emphasis).map((token, i) => (
                        <span
                          key={i}
                          style={{
                            ...(token.color ? { color: token.color } : {}),
                            ...("changed" in token && token.changed
                              ? { backgroundColor: style.word, borderRadius: 3, padding: "1px 0" }
                              : {}),
                          }}
                        >
                          {token.text}
                        </span>
                      ))
                    : " "}
              </span>
            </div>
          );
        })}
      </div>
      {!showAll && lines.length > MAX_RENDERED_LINES && (
        <button
          type="button"
          onClick={() => setShowAll(true)}
          className="m-3 rounded-lg border px-3 py-1.5 text-[12px] cursor-pointer hover:bg-[var(--orion-surface-hover)]"
          style={{ borderColor: "var(--orion-border)", color: "var(--orion-text)" }}
        >
          Show {lines.length - MAX_RENDERED_LINES} more lines
        </button>
      )}
      {file.truncated && (
        <div className="px-4 py-3 text-[12px]" style={{ color: "var(--orion-text-secondary)" }}>
          This file&apos;s diff was cut because it is very long. The counts above are complete.
        </div>
      )}
    </div>
  );
}

function FileCard({ file }: { file: ChangedFile }) {
  const [collapsed, setCollapsed] = useState(false);
  const [copied, setCopied] = useState(false);
  const { dir, name } = splitPath(file.path);
  const copyPatch = () => {
    void navigator.clipboard?.writeText(file.patch).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  };
  const iconButton = "flex h-7 w-7 items-center justify-center rounded-md cursor-pointer hover:bg-[var(--orion-surface-hover)]";
  return (
    <div>
      <div
        className="sticky top-0 z-10 flex items-center justify-between gap-3 border-y px-3.5 py-2"
        style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
      >
        <div className="flex min-w-0 items-center gap-2">
          <FileIcon file={file} />
          <span className="min-w-0 truncate font-mono text-[12.5px]" title={file.path}>
            <span style={{ color: "var(--orion-text-secondary)" }}>{dir}</span>
            <span className="font-medium">{name}</span>
          </span>
          {statusLabel(file) && (
            <span
              className="shrink-0 rounded-full px-2 py-0.5 text-[10.5px]"
              style={{ backgroundColor: "rgba(150,150,150,0.16)", color: "var(--orion-text-secondary)" }}
            >
              {statusLabel(file)}
            </span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Counts additions={file.additions} deletions={file.deletions} />
          <button
            type="button"
            onClick={copyPatch}
            className={iconButton}
            style={{ color: "var(--orion-text-secondary)" }}
            title="Copy this file's diff"
            aria-label="Copy this file's diff"
          >
            {copied ? <Check className="h-3.5 w-3.5" style={{ color: "#4CAF74" }} /> : <Copy className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            className={iconButton}
            style={{ color: "var(--orion-text-secondary)" }}
            title={collapsed ? "Expand file" : "Collapse file"}
            aria-label={collapsed ? "Expand file" : "Collapse file"}
            aria-expanded={!collapsed}
          >
            {collapsed ? <ChevronDown className="h-4 w-4" /> : <ChevronUp className="h-4 w-4" />}
          </button>
        </div>
      </div>
      {!collapsed && <DiffBody file={file} />}
    </div>
  );
}

function ChangesPanelInner({ sessionId, refreshKey, focusPath, focusToken = 0, onClose }: ChangesPanelProps) {
  const [reload, setReload] = useState(0);
  const requestKey = `${sessionId}|${refreshKey}|${reload}`;
  // The latest answer, tagged with the request it belongs to. "Loading" is derived from the tag,
  // and the previous diff stays on screen while a refresh is in flight.
  const [result, setResult] = useState<{ key: string; data?: SessionChanges; error?: string } | null>(null);
  const [picked, setPicked] = useState<{ path: string; token: number } | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [width, setWidth] = useState<number>(readStoredWidth);
  const [dragging, setDragging] = useState(false);
  const drag = useRef<{ startX: number; startWidth: number } | null>(null);
  const widthRef = useRef(width);
  const applyWidth = (next: number) => {
    const clamped = Math.round(Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, next)));
    widthRef.current = clamped;
    setWidth(clamped);
  };
  const saveWidth = () => {
    try {
      window.localStorage.setItem(WIDTH_KEY, String(widthRef.current));
    } catch {
      // Not persisting is harmless.
    }
  };
  useEffect(() => {
    let cancelled = false;
    api
      .getSessionChanges(sessionId)
      .then((response) => {
        if (!cancelled) setResult({ key: requestKey, data: response });
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setResult({ key: requestKey, error: err instanceof Error ? err.message : "Could not load the changes." });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [sessionId, requestKey]);
  const loading = result?.key !== requestKey;
  const data = result?.data ?? null;
  const error = result && result.key === requestKey ? (result.error ?? null) : null;
  const files = data?.files ?? [];
  // A file picked by hand wins until the chat asks for another one (new token).
  const wanted = picked && picked.token === focusToken ? picked.path : focusPath;
  const index = Math.max(0, files.findIndex((f) => f.path === wanted));
  const file = files[index];
  const large = data ? isLargeDiff(files.length, data.additions, data.deletions) : false;
  const select = (next: number) => {
    const target = files[(next + files.length) % files.length];
    if (target) setPicked({ path: target.path, token: focusToken });
  };
  const go = (delta: number) => select(index + delta);
  const headerButton =
    "flex h-8 w-8 items-center justify-center rounded-lg cursor-pointer hover:bg-[var(--orion-surface-hover)]";
  const pill =
    "inline-flex min-w-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px] whitespace-nowrap";
  const branchLabel = data?.head_branch ?? null;

  return (
    <aside
      className={`relative flex h-full shrink-0 flex-col border-l ${dragging ? "select-none" : ""}`}
      style={{
        width: expanded ? "75%" : width,
        minWidth: MIN_WIDTH,
        maxWidth: "75%",
        backgroundColor: "var(--orion-bg)",
        borderColor: "var(--orion-border)",
        color: "var(--orion-text)",
      }}
      aria-label="Changes"
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize changes panel"
        aria-valuenow={width}
        aria-valuemin={MIN_WIDTH}
        aria-valuemax={MAX_WIDTH}
        tabIndex={0}
        title="Drag to resize. Double-click to reset."
        className="group absolute -left-1.5 top-0 z-20 flex h-full w-3 cursor-col-resize touch-none justify-center"
        onPointerDown={(e) => {
          e.preventDefault();
          e.currentTarget.setPointerCapture(e.pointerId);
          drag.current = { startX: e.clientX, startWidth: widthRef.current };
          setExpanded(false);
          setDragging(true);
        }}
        onPointerMove={(e) => {
          if (drag.current) applyWidth(drag.current.startWidth + (drag.current.startX - e.clientX));
        }}
        onPointerUp={(e) => {
          if (!drag.current) return;
          drag.current = null;
          setDragging(false);
          if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
          saveWidth();
        }}
        onPointerCancel={() => {
          drag.current = null;
          setDragging(false);
        }}
        onDoubleClick={() => {
          setExpanded(false);
          applyWidth(DEFAULT_WIDTH);
          saveWidth();
        }}
        onKeyDown={(e) => {
          if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
          e.preventDefault();
          setExpanded(false);
          applyWidth(widthRef.current + (e.key === "ArrowLeft" ? 32 : -32));
          saveWidth();
        }}
      >
        <span
          className="pointer-events-none absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 transition-opacity"
          style={{
            backgroundColor: "var(--orion-accent, #7CFF00)",
            opacity: dragging ? 1 : 0,
          }}
        />
        <span
          className="pointer-events-none absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"
          style={{ backgroundColor: "var(--orion-accent, #7CFF00)" }}
        />
      </div>

      <div
        className="flex h-[50px] shrink-0 items-center justify-between gap-3 border-b px-3"
        style={{ borderColor: "var(--orion-border)" }}
      >
        <span
          className="inline-flex items-center gap-2 rounded-lg border py-1 pl-2.5 pr-1 text-[12.5px] font-medium"
          style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
        >
          <GitCompare className="h-3.5 w-3.5" />
          Changes
          <button
            type="button"
            onClick={onClose}
            className="flex h-5 w-5 items-center justify-center rounded cursor-pointer hover:bg-[var(--orion-surface-hover)]"
            style={{ color: "var(--orion-text-secondary)" }}
            title="Close"
            aria-label="Close changes panel"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </span>
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            onClick={() => setReload((n) => n + 1)}
            className={headerButton}
            style={{ color: "var(--orion-text-secondary)" }}
            title="Refresh changes"
            aria-label="Refresh changes"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className={headerButton}
            style={{ color: "var(--orion-text-secondary)" }}
            title={expanded ? "Restore width" : "Make wider"}
            aria-label={expanded ? "Restore panel width" : "Make panel wider"}
          >
            {expanded ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>

      {data?.available && files.length > 0 && (
        <div className="relative flex shrink-0 items-center gap-2 px-3 py-2.5">
          <button
            type="button"
            onClick={() => files.length > 1 && setMenuOpen((v) => !v)}
            className={`${pill} ${files.length > 1 ? "cursor-pointer hover:bg-[var(--orion-surface-hover)]" : "cursor-default"}`}
            style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
            aria-haspopup="listbox"
            aria-expanded={menuOpen}
            aria-label="Choose a changed file"
          >
            <span>{files.length === 1 ? "1 file" : `${index + 1} of ${files.length} files`}</span>
            {files.length > 1 && <ChevronDown className="h-3.5 w-3.5 opacity-70" />}
            <Counts additions={data.additions} deletions={data.deletions} />
          </button>
          {branchLabel && (
            <span
              className={`${pill} max-w-[55%]`}
              style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
              title={data.base_branch ? `${branchLabel} \u2192 ${data.base_branch}` : branchLabel}
            >
              <GitBranch className="h-3.5 w-3.5 shrink-0 opacity-70" />
              <span className="truncate">{branchLabel}</span>
            </span>
          )}
          {menuOpen && (
            <>
              <div className="fixed inset-0 z-30" onClick={() => setMenuOpen(false)} aria-hidden="true" />
              <div
                role="listbox"
                aria-label="Changed files"
                className="absolute left-3 top-[calc(100%-2px)] z-40 max-h-[320px] w-[min(520px,calc(100%-24px))] overflow-y-auto rounded-xl border p-1 shadow-xl"
                style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
              >
                {files.map((f, i) => {
                  const parts = splitPath(f.path);
                  return (
                    <button
                      key={f.path}
                      type="button"
                      role="option"
                      aria-selected={i === index}
                      onClick={() => {
                        select(i);
                        setMenuOpen(false);
                      }}
                      className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-lg px-2.5 py-1.5 text-left hover:bg-[var(--orion-surface-hover)]"
                    >
                      <span className="flex min-w-0 items-center gap-2 font-mono text-[12px]">
                        <Check className="h-3.5 w-3.5 shrink-0" style={{ opacity: i === index ? 1 : 0 }} />
                        <span className="truncate">
                          <span style={{ color: "var(--orion-text-secondary)" }}>{parts.dir}</span>
                          {parts.name}
                        </span>
                      </span>
                      <Counts additions={f.additions} deletions={f.deletions} size={11.5} />
                    </button>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto">
        {loading && !data && (
          <div className="flex items-center gap-2 px-4 py-6 text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading changes{"\u2026"}
          </div>
        )}
        {error && (
          <div className="m-4 rounded-xl border px-3.5 py-3 text-[12.5px]" style={{ borderColor: "rgba(217,107,107,0.45)", color: "#D96B6B" }}>
            {error}
          </div>
        )}
        {data && !data.available && (
          <div className="px-4 py-6 text-[13px]" style={{ color: "var(--orion-text-secondary)" }}>
            {data.reason ?? "Changes are not available for this conversation."}
          </div>
        )}
        {data?.available && files.length === 0 && !error && (
          <div className="flex flex-col items-center gap-2 px-6 py-14 text-center" style={{ color: "var(--orion-text-secondary)" }}>
            <FileDiff className="h-6 w-6 opacity-70" />
            <div className="text-[13.5px]" style={{ color: "var(--orion-text)" }}>
              No changes yet
            </div>
            <div className="max-w-[300px] text-[12.5px]">
              When ORION edits files in this conversation, the git diff appears here.
            </div>
          </div>
        )}
        {data?.available && file && (
          <div>
            {data.source === "proposal" && (
              <Notice>
                {data.partial
                  ? "The workspace is closed. Showing the saved preview of the proposed changes, which is cut after the first part of a long diff."
                  : "The workspace is closed. Showing the saved diff of the proposed changes."}
              </Notice>
            )}
            {large && (
              <Notice>
                <div>This diff is large, showing one file at a time</div>
                <div className="mt-1.5 flex items-center gap-1">
                  <button type="button" onClick={() => go(-1)} aria-label="Previous file" className="flex h-6 w-6 items-center justify-center rounded cursor-pointer hover:bg-[var(--orion-surface-hover)]">
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                  <button type="button" onClick={() => go(1)} aria-label="Next file" className="flex h-6 w-6 items-center justify-center rounded cursor-pointer hover:bg-[var(--orion-surface-hover)]">
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
              </Notice>
            )}
            {!large && files.length > 1 && (
              <div className="flex items-center gap-1 px-3 pb-2.5">
                <button type="button" onClick={() => go(-1)} aria-label="Previous file" className="flex h-7 w-7 items-center justify-center rounded-lg border cursor-pointer hover:bg-[var(--orion-surface-hover)]" style={{ borderColor: "var(--orion-border)" }}>
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <button type="button" onClick={() => go(1)} aria-label="Next file" className="flex h-7 w-7 items-center justify-center rounded-lg border cursor-pointer hover:bg-[var(--orion-surface-hover)]" style={{ borderColor: "var(--orion-border)" }}>
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            )}
            <FileCard key={file.path} file={file} />
            {data.files_omitted && (
              <div className="px-4 py-3 text-[12px]" style={{ color: "var(--orion-text-secondary)" }}>
                More files changed than can be shown here.
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}

export function ChangesPanel(props: ChangesPanelProps) {
  return (
    <ErrorBoundary
      fallback={
        <aside
          className="flex h-full shrink-0 flex-col items-start gap-3 border-l p-5 text-[13px]"
          style={{
            width: "clamp(380px, 46%, 760px)",
            backgroundColor: "var(--orion-bg)",
            borderColor: "var(--orion-border)",
            color: "var(--orion-text-secondary)",
          }}
        >
          <span>The changes could not be displayed.</span>
          <button
            type="button"
            onClick={props.onClose}
            className="rounded-lg border px-3 py-1.5 text-[12px] cursor-pointer hover:bg-[var(--orion-surface-hover)]"
            style={{ borderColor: "var(--orion-border)", color: "var(--orion-text)" }}
          >
            Close
          </button>
        </aside>
      }
    >
      <ChangesPanelInner {...props} />
    </ErrorBoundary>
  );
}
