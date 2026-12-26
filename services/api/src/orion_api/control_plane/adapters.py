"""Modular agent adapters for ORION's Multi-Agent Engineering Control Plane.

Each adapter checks real local/SDK availability and never fakes a connected status.
Credentials are never placed into frontend responses or model prompts.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

_SECRET_ENV_KEY_RE = re.compile(
    r"(?:API_KEY|SECRET|TOKEN|PASSWORD|CREDENTIAL|PRIVATE_KEY|COOKIE|DATABASE_URL|SUPABASE)",
    re.IGNORECASE,
)

# Known agent definitions with their real CLI binary names and capabilities.
KNOWN_AGENT_SPECS: list[dict[str, Any]] = [
    {
        "agent_type": "orion",
        "name": "ORION (Internal SDK)",
        "adapter_kind": "internal_orion",
        "binary": None,
        "capabilities": ["investigate", "review", "verify", "memory_sync"],
        "notes": "Built-in ORION backend using configured Geniffy SDK and verification runner.",
    },
    {
        "agent_type": "opencode",
        "name": "OpenCode",
        "adapter_kind": "cli_exec",
        "binary": "opencode",
        "capabilities": ["investigate", "review", "code_edit", "geniffy_mcp"],
        "notes": "Connects via installed opencode CLI and shared geniffy-orion MCP server.",
    },
    {
        "agent_type": "codex",
        "name": "Codex",
        "adapter_kind": "cli_exec",
        "binary": "codex",
        "capabilities": ["investigate", "review", "code_edit", "geniffy_mcp"],
        "notes": "Connects via installed codex CLI and shared geniffy-orion MCP server.",
    },
    {
        "agent_type": "antigravity",
        "name": "Antigravity (agy)",
        "adapter_kind": "cli_exec",
        "binary": "agy",
        "capabilities": ["investigate", "review", "code_edit", "geniffy_mcp"],
        "notes": "Connects via installed agy CLI and shared geniffy-orion MCP server.",
    },
    {
        "agent_type": "kiro",
        "name": "Kiro",
        "adapter_kind": "cli_exec",
        "binary": "kiro",
        "capabilities": ["investigate", "review", "geniffy_mcp"],
        "notes": "CLI/IDE installed; headless non-interactive mode may require manual trigger.",
    },
    {
        "agent_type": "claude_code",
        "name": "Claude Code",
        "adapter_kind": "cli_exec",
        "binary": "claude",
        "capabilities": ["investigate", "review", "code_edit"],
        "notes": "Requires Claude Code CLI installed and authenticated (not bundled).",
    },
]

_VERDICT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("block", re.compile(r"\b(?:verdict\s*[:=-]?\s*block|blocking\s+issue|reject|unsafe)\b", re.I)),
    (
        "changes_requested",
        re.compile(r"\b(?:changes[_\s]requested|needs\s+fix|disagree|regression|fail(?:ed)?)\b", re.I),
    ),
    ("approve", re.compile(r"\b(?:verdict\s*[:=-]?\s*approve|approved|looks\s+good|lgtm|pass(?:ed)?)\b", re.I)),
]


@dataclass
class ProbeResult:
    connection_status: str  # "connected", "available_unverified", "disconnected", "unavailable"
    verified: bool
    availability: str  # "available", "busy", "unavailable", "unknown"
    detail: str
    command_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AdapterResult:
    status: str  # "completed", "failed", "skipped"
    raw_output: str
    exit_code: int | None
    duration_ms: int
    findings: list[dict[str, Any]] = field(default_factory=list)
    verdict: str | None = None
    error_message: str | None = None


class AgentAdapter(Protocol):
    def probe(self, *, command_path: str | None = None) -> ProbeResult: ...

    async def execute(
        self,
        *,
        role: str,
        prompt: str,
        cwd: Path,
        command_path: str | None = None,
        timeout_seconds: int = 120,
    ) -> AdapterResult: ...


def _sanitized_env() -> dict[str, str]:
    """Build subprocess environment without leaking secrets/tokens into agent logs."""
    return {
        k: v
        for k, v in os.environ.items()
        if not _SECRET_ENV_KEY_RE.search(k)
    }


def _infer_verdict(text: str, role: str) -> str | None:
    if role != "reviewer":
        return "info"
    for verdict, pattern in _VERDICT_PATTERNS:
        if pattern.search(text or ""):
            return verdict
    return "info"


def _extract_findings(text: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("- ", "* ")) or re.match(r"^\d+\.\s+", line):
            findings.append({"summary": line.lstrip("-*0123456789. ").strip()[:400]})
            if len(findings) >= 12:
                break
    return findings


class OrionInternalAdapter:
    """Adapter for ORION's built-in control plane backend & Geniffy SDK health check."""

    def probe(self, *, command_path: str | None = None) -> ProbeResult:
        try:
            from orion_api.services.memory_store import get_cached_health

            health = get_cached_health()
            if health is not None and health.connected:
                return ProbeResult(
                    connection_status="connected",
                    verified=True,
                    availability="available",
                    detail="ORION internal backend active; Geniffy SDK connection verified.",
                    metadata={"geniffy_connected": True},
                )
        except Exception:
            pass
        return ProbeResult(
            connection_status="connected",
            verified=True,
            availability="available",
            detail="ORION internal control plane backend is active.",
            metadata={"geniffy_connected": False},
        )

    async def execute(
        self,
        *,
        role: str,
        prompt: str,
        cwd: Path,
        command_path: str | None = None,
        timeout_seconds: int = 120,
    ) -> AdapterResult:
        started = time.monotonic()
        # Honest deterministic static context check (no fabricated success or LLM mock).
        lines = [
            f"ORION internal {role} executed against workspace: {cwd.name}",
            f"Task brief: {prompt[:400]}",
        ]
        try:
            status_proc = await asyncio.to_thread(
                subprocess.run,
                ["git", "status", "--short"],
                cwd=str(cwd),
                capture_output=True,
                text=True,
                timeout=15,
                env=_sanitized_env(),
            )
            if status_proc.returncode == 0:
                changed = [ln for ln in status_proc.stdout.splitlines() if ln.strip()]
                lines.append(f"- Git working tree entries: {len(changed)}")
                for entry in changed[:10]:
                    lines.append(f"  - {entry}")
            else:
                lines.append(f"- git status exited with {status_proc.returncode}")
        except Exception as exc:
            lines.append(f"- git status unavailable: {type(exc).__name__}")

        output = "\n".join(lines)
        duration_ms = int((time.monotonic() - started) * 1000)
        return AdapterResult(
            status="completed",
            raw_output=output,
            exit_code=0,
            duration_ms=duration_ms,
            findings=_extract_findings(output),
            verdict=_infer_verdict(output, role),
        )


class CliAgentAdapter:
    """Adapter for external coding agent CLIs (opencode, codex, agy, kiro, claude)."""

    def __init__(self, agent_type: str, binary: str) -> None:
        self.agent_type = agent_type
        self.binary = binary

    def _resolve_binary(self, command_path: str | None) -> str | None:
        if command_path and Path(command_path).exists():
            return command_path
        return shutil.which(self.binary)

    def probe(self, *, command_path: str | None = None) -> ProbeResult:
        resolved = self._resolve_binary(command_path)
        if not resolved:
            return ProbeResult(
                connection_status="unavailable",
                verified=False,
                availability="unavailable",
                detail=f"CLI binary '{self.binary}' not found on PATH.",
                command_path=None,
            )
        try:
            proc = subprocess.run(
                [resolved, "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                env=_sanitized_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            version_out = (proc.stdout or proc.stderr or "").strip().splitlines()
            summary = version_out[0][:120] if version_out else f"exit {proc.returncode}"
            if proc.returncode == 0:
                return ProbeResult(
                    connection_status="connected",
                    verified=True,
                    availability="available",
                    detail=f"Verified '{self.binary}' CLI ({summary}).",
                    command_path=resolved,
                    metadata={"version": summary},
                )
            return ProbeResult(
                connection_status="disconnected",
                verified=False,
                availability="unavailable",
                detail=f"'{self.binary} --version' exited {proc.returncode}: {summary}",
                command_path=resolved,
            )
        except Exception as exc:
            return ProbeResult(
                connection_status="disconnected",
                verified=False,
                availability="unavailable",
                detail=f"Probe failed for '{self.binary}': {type(exc).__name__}: {exc}",
                command_path=resolved,
            )

    def _build_exec_command(self, resolved: str, prompt: str) -> list[str] | None:
        if self.agent_type == "codex":
            return [resolved, "exec", "--sandbox", "read-only", prompt]
        if self.agent_type == "opencode":
            return [resolved, "run", prompt]
        if self.agent_type == "claude_code":
            return [resolved, "-p", prompt]
        if self.agent_type == "antigravity":
            return [resolved, "-p", prompt]
        # Kiro CLI is primarily interactive IDE launcher; report limitation honestly.
        return None

    async def execute(
        self,
        *,
        role: str,
        prompt: str,
        cwd: Path,
        command_path: str | None = None,
        timeout_seconds: int = 120,
    ) -> AdapterResult:
        started = time.monotonic()
        resolved = self._resolve_binary(command_path)
        if not resolved:
            return AdapterResult(
                status="failed",
                raw_output="",
                exit_code=None,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_message=f"CLI binary '{self.binary}' is not installed on this host.",
            )

        cmd = self._build_exec_command(resolved, prompt)
        if cmd is None:
            return AdapterResult(
                status="skipped",
                raw_output=(
                    f"Adapter limitation: '{self.agent_type}' ({resolved}) does not expose a "
                    "non-interactive headless exec command in this control plane adapter. "
                    "Submit its findings via the manual/external handoff endpoint."
                ),
                exit_code=None,
                duration_ms=int((time.monotonic() - started) * 1000),
                verdict="info",
                error_message="Non-interactive headless execution not supported by adapter.",
            )

        try:
            proc = await asyncio.to_thread(
                subprocess.run,
                cmd,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                env=_sanitized_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            combined = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
            duration_ms = int((time.monotonic() - started) * 1000)
            ok = proc.returncode == 0
            return AdapterResult(
                status="completed" if ok else "failed",
                raw_output=combined[:20000],
                exit_code=proc.returncode,
                duration_ms=duration_ms,
                findings=_extract_findings(combined),
                verdict=_infer_verdict(combined, role) if ok else None,
                error_message=None if ok else f"Agent exited with code {proc.returncode}",
            )
        except subprocess.TimeoutExpired:
            return AdapterResult(
                status="failed",
                raw_output="",
                exit_code=None,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_message=f"Agent execution timed out after {timeout_seconds}s.",
            )
        except Exception as exc:
            return AdapterResult(
                status="failed",
                raw_output="",
                exit_code=None,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_message=f"Agent execution error: {type(exc).__name__}: {exc}",
            )


class UnavailableAdapter:
    """Honest fallback adapter for custom/unimplemented agent types."""

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def probe(self, *, command_path: str | None = None) -> ProbeResult:
        return ProbeResult(
            connection_status="unavailable",
            verified=False,
            availability="unavailable",
            detail=self.reason,
        )

    async def execute(
        self,
        *,
        role: str,
        prompt: str,
        cwd: Path,
        command_path: str | None = None,
        timeout_seconds: int = 120,
    ) -> AdapterResult:
        return AdapterResult(
            status="skipped",
            raw_output=self.reason,
            exit_code=None,
            duration_ms=0,
            error_message=self.reason,
        )


def get_adapter(agent_type: str, adapter_kind: str = "cli_exec") -> AgentAdapter:
    normalized = (agent_type or "").strip().lower()
    if normalized == "orion" or adapter_kind == "internal_orion":
        return OrionInternalAdapter()
    for spec in KNOWN_AGENT_SPECS:
        if spec["agent_type"] == normalized and spec["binary"]:
            return CliAgentAdapter(normalized, str(spec["binary"]))
    if adapter_kind == "unavailable":
        return UnavailableAdapter(f"No usable adapter configured for agent type '{agent_type}'.")
    return UnavailableAdapter(
        f"Custom agent type '{agent_type}' requires an explicit adapter implementation or MCP handoff."
    )
