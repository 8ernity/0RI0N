/**
 * Turns the agent's recorded tool calls into short, readable steps for the chat
 * ("Read 3 files", "Edited 2 files", "Ran 2 commands"). Pure functions, no React:
 * everything shown here comes from what ORION actually recorded for the turn.
 */

import type { ToolCallRecord } from "../types/contracts";

export type StepKind = "explore" | "scan" | "edit" | "command" | "verify" | "review" | "deliver" | "other";
export type StepStatus = "ok" | "failed" | "blocked";

export interface ActivityItem {
  key: string;
  tool: string;
  text: string;
  mono: boolean;
  status: StepStatus;
  exitCode?: number;
  durationMs?: number;
  detail?: string;
  /** Set for file edits; the chat uses it to open that file in the Changes panel. */
  path?: string;
}

export interface ActivityStep {
  key: string;
  kind: StepKind;
  title: string;
  subtitle?: string;
  status: StepStatus;
  durationMs: number;
  items: ActivityItem[];
}

const EXPLORE_TOOLS = new Set(["github_file_tree", "github_read_file", "read_file", "list_directory", "search_code"]);
const READ_TOOLS = new Set(["github_read_file", "read_file"]);
const TREE_TOOLS = new Set(["github_file_tree", "list_directory"]);
const EDIT_TOOLS = new Set(["write_file", "fix_lockfile_vulnerabilities"]);

export function formatDuration(ms?: number): string | null {
  if (typeof ms !== "number" || Number.isNaN(ms) || ms < 0) return null;
  if (ms < 1000) return "<1s";
  const total = Math.round(ms / 1000);
  if (total < 60) return `${total}s`;
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return secs > 0 ? `${mins}m ${secs}s` : `${mins}m`;
}

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function capitalize(text: string): string {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : text;
}

function clip(text: unknown, max = 90): string {
  const single = (typeof text === "string" ? text : "").replace(/\s+/g, " ").trim();
  return single.length > max ? `${single.slice(0, max - 1)}…` : single;
}

function str(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/** Recorded errors are usually text but can be objects (for example `{code, message}`). */
export function errorText(value: unknown): string {
  if (typeof value === "string") return value;
  if (value && typeof value === "object") {
    const record = value as Record<string, unknown>;
    for (const key of ["message", "detail", "error", "code"]) {
      if (typeof record[key] === "string" && record[key]) return record[key] as string;
    }
    try {
      return JSON.stringify(value);
    } catch {
      return "";
    }
  }
  return "";
}

export function kindOf(call: ToolCallRecord): StepKind {
  const tool = call.tool ?? "";
  if (EXPLORE_TOOLS.has(tool)) return "explore";
  if (tool === "security_scan") return "scan";
  if (EDIT_TOOLS.has(tool)) return "edit";
  if (tool === "run_verification") return "verify";
  if (tool === "terminal_exec") return call.verification ? "verify" : "command";
  if (tool === "git_diff") return "review";
  if (tool === "prepare_draft_pr") return "deliver";
  return "other";
}

function statusOf(call: ToolCallRecord): StepStatus {
  const status = (call.status ?? "").toLowerCase();
  if (status === "blocked") return "blocked";
  if (["failed", "error", "timed_out", "unavailable"].includes(status)) return "failed";
  if (call.verification && call.verification.passed === false) return "failed";
  if (typeof call.exit_code === "number" && call.exit_code !== 0) return "failed";
  return "ok";
}

function itemOf(call: ToolCallRecord, index: number): ActivityItem {
  const tool = call.tool ?? "unknown";
  const args = call.arguments ?? {};
  const status = statusOf(call);
  const base = { key: `${index}-${tool}`, tool, status, durationMs: call.duration_ms };
  const message = errorText(call.error);
  const detail = message && status !== "ok" ? clip(message, 160) : undefined;

  switch (tool) {
    case "terminal_exec":
      return { ...base, text: clip(str(args.command) || "command", 200), mono: true, exitCode: call.exit_code, detail };
    case "run_verification": {
      const name = call.verification?.check_name || str(args.check_name) || "verification";
      return { ...base, text: clip(name, 200), mono: true, exitCode: call.verification?.exit_code ?? call.exit_code, detail };
    }
    case "write_file": {
      const path = str(args.path);
      return { ...base, text: path || "file", mono: true, path: path || undefined, detail };
    }
    case "fix_lockfile_vulnerabilities": {
      const dir = str(args.directory) || ".";
      return { ...base, text: `npm audit fix --package-lock-only (${dir})`, mono: true, exitCode: call.exit_code, detail };
    }
    case "github_read_file":
    case "read_file":
      return { ...base, text: str(args.path) || call.source_file?.path || "file", mono: true, detail };
    case "github_file_tree":
      return { ...base, text: str(args.prefix) ? `file tree: ${str(args.prefix)}` : "file tree", mono: false, detail };
    case "list_directory":
      return { ...base, text: `list ${str(args.path) || "."}`, mono: true, detail };
    case "search_code":
      return { ...base, text: `search: ${clip(str(args.query) || str(args.pattern) || "code", 120)}`, mono: false, detail };
    case "security_scan":
      return { ...base, text: "Security scan of the repository", mono: false, detail };
    case "git_diff":
      return { ...base, text: "git diff", mono: true, detail };
    case "prepare_draft_pr":
      return { ...base, text: clip(str(args.title) || "Draft pull request", 120), mono: false, detail };
    default:
      return { ...base, text: tool, mono: true, detail };
  }
}

function describe(kind: StepKind, calls: ToolCallRecord[], items: ActivityItem[]): { title: string; subtitle?: string } {
  switch (kind) {
    case "explore": {
      const reads = new Set(
        items.filter((i) => READ_TOOLS.has(i.tool)).map((i) => i.text),
      ).size;
      const trees = items.filter((i) => TREE_TOOLS.has(i.tool)).length;
      const searches = items.filter((i) => i.tool === "search_code").length;
      const parts: string[] = [];
      if (trees) parts.push("browsed the file tree");
      if (searches) parts.push(searches === 1 ? "searched the code" : `searched the code ${searches} times`);
      if (reads) parts.push(`read ${plural(reads, "file")}`);
      return { title: capitalize(parts.join(", ") || "Explored the repository") };
    }
    case "scan": {
      const scan = calls.find((c) => c.security_scan)?.security_scan;
      const files = scan?.coverage?.files_scanned?.length;
      const findings = scan?.findings?.length;
      return {
        title: typeof files === "number" ? `Scanned ${plural(files, "file")} for vulnerabilities` : "Ran a security scan",
        subtitle: typeof findings === "number" ? `${plural(findings, "potential finding")}` : undefined,
      };
    }
    case "edit": {
      const files = new Set(items.filter((i) => i.tool === "write_file" && i.status === "ok").map((i) => i.path ?? i.text));
      const lock = items.some((i) => i.tool === "fix_lockfile_vulnerabilities" && i.status === "ok");
      const attempted = new Set(items.filter((i) => i.tool === "write_file").map((i) => i.path ?? i.text));
      const parts: string[] = [];
      if (files.size) parts.push(`edited ${plural(files.size, "file")}`);
      if (lock) parts.push("updated the dependency lockfile");
      const names = [...files];
      const shown = names.slice(0, 2).join(", ");
      const more = names.length > 2 ? ` +${names.length - 2} more` : "";
      if (!parts.length) {
        return { title: attempted.size ? `Could not edit ${plural(attempted.size, "file")}` : "Tried to change files" };
      }
      return { title: capitalize(parts.join(", ")), subtitle: shown ? `${shown}${more}` : undefined };
    }
    case "command": {
      const failed = items.filter((i) => i.status !== "ok").length;
      return {
        title: `Ran ${plural(items.length, "command")}`,
        subtitle: failed ? `${failed} failed` : items.length === 1 ? clip(items[0].text, 70) : undefined,
      };
    }
    case "verify": {
      const failed = items.filter((i) => i.status !== "ok").length;
      const passedAll = failed === 0;
      return {
        title: items.length === 1 ? `Ran ${clip(items[0].text, 60)}` : `Checked ${plural(items.length, "verification")}`,
        subtitle: passedAll ? "passed" : `${failed} failed`,
      };
    }
    case "review":
      return { title: "Reviewed the changes" };
    case "deliver":
      return { title: "Prepared a draft pull request", subtitle: items[0]?.text };
    default:
      return { title: `Ran ${[...new Set(items.map((i) => i.tool))].join(", ")}` };
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function num(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

/**
 * Recorded calls come from the server as untyped JSON and have changed shape over time.
 * Coerce every field to the type the rest of this file expects so one odd record can never
 * throw while the conversation renders.
 */
export function normalizeCall(raw: unknown): ToolCallRecord {
  const call = isRecord(raw) ? raw : {};
  const scan = isRecord(call.security_scan) ? call.security_scan : undefined;
  const coverage = scan && isRecord(scan.coverage) ? scan.coverage : undefined;
  const verification = isRecord(call.verification) ? call.verification : undefined;
  const source = isRecord(call.source_file) ? call.source_file : undefined;
  return {
    tool: typeof call.tool === "string" ? call.tool : undefined,
    status: typeof call.status === "string" ? call.status : undefined,
    error: typeof call.error === "string" || isRecord(call.error) ? call.error : undefined,
    duration_ms: num(call.duration_ms),
    exit_code: num(call.exit_code),
    initiator: typeof call.initiator === "string" ? call.initiator : undefined,
    arguments: isRecord(call.arguments) ? call.arguments : {},
    verification: verification
      ? {
          check_name: typeof verification.check_name === "string" ? verification.check_name : undefined,
          passed: typeof verification.passed === "boolean" ? verification.passed : undefined,
          exit_code: num(verification.exit_code),
        }
      : undefined,
    source_file: source ? { path: typeof source.path === "string" ? source.path : undefined } : undefined,
    security_scan: scan
      ? {
          coverage: coverage
            ? { files_scanned: Array.isArray(coverage.files_scanned) ? (coverage.files_scanned as string[]) : undefined }
            : undefined,
          findings: Array.isArray(scan.findings) ? scan.findings : undefined,
        }
      : undefined,
  };
}

/** Groups consecutive calls of the same kind into one step, in the order they ran. */
export function buildActivitySteps(rawCalls: unknown[]): ActivityStep[] {
  const calls = rawCalls.map(normalizeCall);
  const steps: ActivityStep[] = [];
  let currentCalls: ToolCallRecord[] = [];
  let currentKind: StepKind | null = null;
  let startIndex = 0;

  const flush = () => {
    if (currentKind === null || currentCalls.length === 0) return;
    const items = currentCalls.map((call, offset) => itemOf(call, startIndex + offset));
    const { title, subtitle } = describe(currentKind, currentCalls, items);
    const failed = items.some((i) => i.status === "failed");
    const blocked = items.some((i) => i.status === "blocked");
    steps.push({
      key: `step-${steps.length}-${currentKind}`,
      kind: currentKind,
      title,
      subtitle,
      status: failed ? "failed" : blocked ? "blocked" : "ok",
      durationMs: items.reduce((sum, i) => sum + (i.durationMs ?? 0), 0),
      items,
    });
  };

  calls.forEach((call, index) => {
    const kind = kindOf(call);
    if (kind !== currentKind) {
      flush();
      currentKind = kind;
      currentCalls = [];
      startIndex = index;
    }
    currentCalls.push(call);
  });
  flush();
  return steps;
}

/** The call ORION is running right now, as reported by the server. */
export interface LiveCurrent {
  tool: string;
  arguments?: Record<string, unknown>;
  elapsed_ms?: number;
}

/** What to say while a call is still running ("Running a command", "Reading app/main.py"). */
export function liveLabel(current: LiveCurrent): { text: string; detail?: string } {
  const args = isRecord(current.arguments) ? current.arguments : {};
  switch (current.tool) {
    case "github_file_tree":
      return { text: "Browsing the file tree", detail: str(args.prefix) || undefined };
    case "github_read_file":
    case "read_file":
      return { text: "Reading", detail: str(args.path) || undefined };
    case "list_directory":
      return { text: "Listing", detail: str(args.path) || "." };
    case "search_code":
      return { text: "Searching the code", detail: clip(str(args.query) || str(args.pattern), 80) || undefined };
    case "terminal_exec":
      return { text: "Running a command", detail: clip(str(args.command), 120) || undefined };
    case "run_verification":
      return { text: "Running a verification", detail: clip(str(args.check_name), 80) || undefined };
    case "write_file":
      return { text: "Editing", detail: str(args.path) || undefined };
    case "fix_lockfile_vulnerabilities":
      return { text: "Updating the dependency lockfile", detail: str(args.directory) || undefined };
    case "git_diff":
      return { text: "Reviewing the changes" };
    case "prepare_draft_pr":
      return { text: "Preparing a draft pull request", detail: clip(str(args.title), 80) || undefined };
    case "security_scan":
      return { text: "Scanning the repository for vulnerabilities" };
    default:
      return { text: "Working" };
  }
}

type MessageWithTools = {
  tool_call_json?: { tool?: string; arguments?: Record<string, unknown>; calls?: unknown[]; exit_code?: number } | null;
};

/** Recorded calls of an assistant message; older messages that stored one `tool` still work. */
export function toolCallsOf(message: MessageWithTools): ToolCallRecord[] {
  const payload = message.tool_call_json;
  if (!payload) return [];
  if (Array.isArray(payload.calls) && payload.calls.length > 0) {
    return payload.calls.filter((c): c is ToolCallRecord => typeof c === "object" && c !== null);
  }
  return payload.tool ? [{ tool: payload.tool, arguments: payload.arguments, exit_code: payload.exit_code }] : [];
}

/** Distinct files ORION successfully edited in the chat turn (for the "Show git diff" button). */
export function editedPaths(steps: ActivityStep[]): string[] {
  const paths: string[] = [];
  for (const step of steps) {
    for (const item of step.items) {
      if (item.tool === "write_file" && item.status === "ok" && item.path && !paths.includes(item.path)) {
        paths.push(item.path);
      }
    }
  }
  return paths;
}

/** True when the turn changed the workspace, including lockfile fixes that name no single file. */
export function hasWorkspaceEdits(steps: ActivityStep[]): boolean {
  return steps.some((s) => s.kind === "edit" && s.items.some((i) => i.status === "ok"));
}
