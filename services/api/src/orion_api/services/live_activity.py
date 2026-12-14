"""What ORION is doing right now, so the chat can show steps while a reply is still being worked on.

The agent loop records each tool call here as it starts and finishes. The browser polls
``GET /sessions/{id}/activity`` and receives only the calls it has not seen yet. Everything is in memory
and per process: a run that is lost on restart simply stops showing live steps, the saved reply is unaffected.
"""

from __future__ import annotations

import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

KEEP_AFTER_FINISH_SECONDS = 120
MAX_RUN_AGE_SECONDS = 3600
MAX_CALLS = 400
_STRING_LIMIT = 300


@dataclass
class LiveRun:
    session_id: str
    user_id: str
    started_at: float = field(default_factory=time.time)
    calls: list[dict[str, Any]] = field(default_factory=list)
    current: dict[str, Any] | None = None
    phase: str = "Starting"
    finished_at: float | None = None


_RUNS: dict[str, LiveRun] = {}
_ACTIVE: ContextVar[LiveRun | None] = ContextVar("orion_live_run", default=None)


def _purge(now: float) -> None:
    for session_id, run in list(_RUNS.items()):
        finished = run.finished_at is not None and now - run.finished_at > KEEP_AFTER_FINISH_SECONDS
        if finished or now - run.started_at > MAX_RUN_AGE_SECONDS:
            del _RUNS[session_id]


def start_run(session_id: str, user_id: str) -> LiveRun:
    """Begins tracking a run. Calls made later in the same task report to it."""
    _purge(time.time())
    run = LiveRun(session_id=session_id, user_id=user_id)
    _RUNS[session_id] = run
    _ACTIVE.set(run)
    return run


def finish_run(run: LiveRun) -> None:
    run.finished_at = time.time()
    run.current = None
    run.phase = ""
    if _ACTIVE.get() is run:
        _ACTIVE.set(None)


def get_phase() -> str:
    run = _ACTIVE.get()
    return run.phase if run else ""


def set_phase(text: str) -> None:
    run = _ACTIVE.get()
    if run is not None:
        run.phase = text[:120]


def _short(value: Any) -> Any:
    if isinstance(value, str):
        return value[:_STRING_LIMIT]
    if isinstance(value, bool | int | float) or value is None:
        return value
    return None


def _arguments(arguments: Any) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        return {}
    return {str(k)[:60]: _short(v) for k, v in list(arguments.items())[:12] if _short(v) is not None}


def begin_call(tool: str, arguments: Any) -> None:
    run = _ACTIVE.get()
    if run is not None:
        run.current = {"tool": tool[:80], "arguments": _arguments(arguments), "started_at": time.time()}


def _compact(meta: dict[str, Any], tool: str, started_at: float | None) -> dict[str, Any]:
    call: dict[str, Any] = {
        "tool": str(meta.get("tool") or tool)[:80],
        "arguments": _arguments(meta.get("arguments")),
        "status": str(meta.get("status") or "ok")[:30],
    }
    if isinstance(meta.get("exit_code"), int):
        call["exit_code"] = meta["exit_code"]
    duration = meta.get("duration_ms")
    if isinstance(duration, int | float):
        call["duration_ms"] = int(duration)
    elif started_at is not None:
        call["duration_ms"] = int((time.time() - started_at) * 1000)
    if meta.get("initiator"):
        call["initiator"] = str(meta["initiator"])[:30]
    error = meta.get("error")
    if isinstance(error, str):
        call["error"] = error[:_STRING_LIMIT]
    elif isinstance(error, dict):
        call["error"] = {str(k)[:40]: _short(v) for k, v in list(error.items())[:6]}
    source_file = meta.get("source_file")
    if isinstance(source_file, dict) and isinstance(source_file.get("path"), str):
        call["source_file"] = {"path": source_file["path"][:_STRING_LIMIT]}
    verification = meta.get("verification")
    if isinstance(verification, dict):
        call["verification"] = {
            "check_name": _short(verification.get("check_name")),
            "passed": verification.get("passed") if isinstance(verification.get("passed"), bool) else None,
            "exit_code": verification.get("exit_code") if isinstance(verification.get("exit_code"), int) else None,
        }
    scan = meta.get("security_scan")
    if isinstance(scan, dict):
        raw_coverage = scan.get("coverage")
        coverage: dict[str, Any] = raw_coverage if isinstance(raw_coverage, dict) else {}
        scanned = coverage.get("files_scanned")
        findings = scan.get("findings")
        call["security_scan"] = {
            "coverage": {"files_scanned": [str(p)[:200] for p in (scanned or [])[:2000]]},
            "findings": [
                {"severity": _short(f.get("severity")), "title": _short(f.get("title")), "path": _short(f.get("path"))}
                for f in (findings or [])[:300]
                if isinstance(f, dict)
            ],
        }
    return call


def end_call(meta: dict[str, Any] | None) -> None:
    """Moves the in-flight call to the finished list. ``meta`` is None when the call raised."""
    run = _ACTIVE.get()
    if run is None:
        return
    current = run.current
    run.current = None
    if meta is None or len(run.calls) >= MAX_CALLS:
        return
    tool = current["tool"] if current else "unknown"
    run.calls.append(_compact(meta, tool, current["started_at"] if current else None))


def snapshot(session_id: str, user_id: str, after: int) -> dict[str, Any] | None:
    """Progress for the person who started the run. Anyone else gets nothing."""
    run = _RUNS.get(session_id)
    if run is None or run.user_id != user_id:
        return None
    now = time.time()
    current = None
    if run.current is not None:
        current = {
            "tool": run.current["tool"],
            "arguments": run.current["arguments"],
            "elapsed_ms": int((now - run.current["started_at"]) * 1000),
        }
    return {
        "known": True,
        "running": run.finished_at is None,
        "phase": run.phase,
        "current": current,
        "total": len(run.calls),
        "calls": run.calls[max(0, after) :],
        "elapsed_ms": int((now - run.started_at) * 1000),
        "started_at_ms": int(run.started_at * 1000),
    }
