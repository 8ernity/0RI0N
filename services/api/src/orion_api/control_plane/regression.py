"""Longitudinal Regression Intelligence service.

Monitors historical bugs, vulnerabilities, CI failures, and rejected fixes across
subsequent commits/PRs with deterministic classification and real verification evidence.
"""

from __future__ import annotations

import asyncio
import os
import shlex
import subprocess
import time
from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.control_plane.service import _is_command_allowed, _repo_root
from orion_api.db.models import (
    HistoricalFinding,
    NotificationRecord,
    RegressionCheck,
    WorkspaceMember,
)
from orion_api.logging import redact_string

VALID_CLASSIFICATIONS = frozenset(
    {"NEW", "RECURRED", "STILL_PRESENT", "RESOLVED", "NEEDS_REVIEW", "NOT_REPRODUCED"}
)


def classify_regression(
    *,
    previous_classification: str,
    check_status: str,
    had_fix_commit: bool,
) -> tuple[str, str]:
    """Classify a regression check deterministically.

    Never marks a finding RESOLVED solely because code changed or a check was skipped.
    """
    status_upper = (check_status or "NOT_RUN").upper()
    prev = (previous_classification or "NEW").upper()

    if status_upper == "NOT_RUN":
        return (
            "NEEDS_REVIEW",
            "Verification command was NOT_RUN (unavailable or blocked); never treated as PASS or RESOLVED.",
        )

    if status_upper == "PASS":
        if prev in ("NEW", "NEEDS_REVIEW") and not had_fix_commit:
            return (
                "NOT_REPRODUCED",
                "Targeted check passed (exit 0) without a recorded fix commit; issue not reproduced.",
            )
        return (
            "RESOLVED",
            "Targeted verification command executed and passed (exit 0).",
        )

    # status_upper == "FAIL"
    if prev in ("RESOLVED", "NOT_REPRODUCED") or had_fix_commit:
        return (
            "RECURRED",
            "Previously resolved/mitigated finding failed targeted recheck (exit non-zero).",
        )
    if prev in ("STILL_PRESENT", "RECURRED"):
        return (
            "STILL_PRESENT",
            "Finding continues to fail targeted verification on this commit.",
        )
    return (
        "STILL_PRESENT",
        "Targeted verification failed (exit non-zero); finding confirmed present.",
    )


def _probe_tool_version(binary_path: str) -> str | None:
    try:
        proc = subprocess.run(
            [binary_path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        return out[0][:120] if out else None
    except Exception:
        return None


async def run_regression_check(
    db: AsyncSession,
    *,
    finding: HistoricalFinding,
    command: str | None = None,
    commit_sha: str | None = None,
    branch: str | None = None,
    trigger: str = "manual",
    timeout_seconds: int = 120,
) -> RegressionCheck:
    """Execute a targeted verification check for a HistoricalFinding and record real evidence."""
    cmd = (command or finding.reproduction_command or "").strip()
    cwd = _repo_root()
    started = time.monotonic()

    tool_version: str | None = None
    check_status = "NOT_RUN"
    exit_code: int | None = None
    stdout = ""
    stderr = ""

    if not cmd:
        stderr = "No reproduction_command configured for this finding."
    elif not _is_command_allowed(cmd):
        stderr = "Command blocked by verification allowlist or shell chaining guard."
    else:
        parts = shlex.split(cmd, posix=False)
        venv_candidate = cwd / ".venv" / "Scripts" / f"{parts[0]}.exe"
        if os.name == "nt" and venv_candidate.exists():
            parts[0] = str(venv_candidate)
        tool_version = await asyncio.to_thread(_probe_tool_version, parts[0])
        try:
            proc = await asyncio.to_thread(
                subprocess.run,
                parts,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            exit_code = proc.returncode
            check_status = "PASS" if proc.returncode == 0 else "FAIL"
            stdout = redact_string(proc.stdout or "")[:20000]
            stderr = redact_string(proc.stderr or "")[:20000]
        except Exception as exc:
            check_status = "NOT_RUN"
            stderr = f"Verification could not execute: {type(exc).__name__}: {exc}"

    duration_ms = int((time.monotonic() - started) * 1000)
    new_classification, explanation = classify_regression(
        previous_classification=finding.classification,
        check_status=check_status,
        had_fix_commit=bool(finding.fixed_commit_sha),
    )

    artifact_ref = f"regression:{finding.id}:{uuid4().hex[:8]}"
    check = RegressionCheck(
        id=str(uuid4()),
        finding_id=finding.id,
        workspace_id=finding.workspace_id,
        commit_sha=commit_sha or finding.last_checked_commit_sha,
        branch=branch or finding.branch,
        trigger=trigger,
        command=cmd or "(none)",
        tool_version=tool_version,
        check_status=check_status,
        classification=new_classification,
        explanation=explanation,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        duration_ms=duration_ms,
        artifact_ref=artifact_ref,
        executed_at=datetime.utcnow(),
    )
    db.add(check)

    finding.classification = new_classification
    finding.last_checked_commit_sha = commit_sha or finding.last_checked_commit_sha
    finding.last_checked_at = datetime.utcnow()
    finding.evidence_ref = artifact_ref
    if new_classification == "RECURRED":
        finding.recurrence_count = int(finding.recurrence_count or 0) + 1
    finding.updated_at = datetime.utcnow()

    # Notify workspace members when a finding recurs or remains present on a recheck.
    if new_classification in ("RECURRED", "STILL_PRESENT"):
        member_ids = (
            await db.execute(
                select(WorkspaceMember.user_id).where(
                    WorkspaceMember.workspace_id == finding.workspace_id
                )
            )
        ).scalars().all()
        msg_body = (
            f"{explanation}\n"
            f"Commit: {commit_sha or 'unspecified'}\n"
            f"Files: {', '.join(finding.affected_files_json or []) or 'n/a'}\n"
            f"Evidence: {artifact_ref}"
        )[:2000]
        for uid in member_ids:
            db.add(
                NotificationRecord(
                    id=str(uuid4()),
                    user_id=uid,
                    workspace_id=finding.workspace_id,
                    repo_id=finding.repo_id,
                    event_type=f"regression.{new_classification.lower()}",
                    severity="high" if new_classification == "RECURRED" else finding.severity,
                    title=f"Regression {new_classification}: {finding.title}"[:180],
                    message=msg_body,
                    source_ref=artifact_ref,
                    metadata_json={
                        "finding_id": finding.id,
                        "commit_sha": commit_sha,
                        "target_url": "/mission-control?tab=regressions",
                    },
                )
            )

    await db.commit()
    await db.refresh(check)
    return check


async def trigger_regression_rechecks_for_commit(
    db: AsyncSession,
    *,
    workspace_id: str,
    repo_id: str | None,
    commit_sha: str,
    branch: str,
    changed_files: list[str],
    trigger: str = "github_commit",
) -> list[dict[str, Any]]:
    """Find historical findings overlapping changed files and run targeted rechecks."""
    stmt = (
        select(HistoricalFinding)
        .where(HistoricalFinding.workspace_id == workspace_id)
        .order_by(desc(HistoricalFinding.updated_at))
    )
    if repo_id:
        stmt = stmt.where(HistoricalFinding.repo_id == repo_id)
    candidates = (await db.execute(stmt)).scalars().all()

    changed_set = {f.replace("\\", "/").lstrip("./") for f in changed_files if f}
    matched: list[HistoricalFinding] = []
    for f in candidates:
        tracked = {p.replace("\\", "/").lstrip("./") for p in (f.affected_files_json or [])}
        if not changed_set or not tracked or (changed_set & tracked):
            matched.append(f)

    results: list[dict[str, Any]] = []
    for f in matched[:10]:
        check = await run_regression_check(
            db,
            finding=f,
            command=f.reproduction_command,
            commit_sha=commit_sha,
            branch=branch,
            trigger=trigger,
        )
        results.append(
            {
                "finding_id": f.id,
                "title": f.title,
                "check_id": check.id,
                "check_status": check.check_status,
                "classification": check.classification,
                "explanation": check.explanation,
                "artifact_ref": check.artifact_ref,
            }
        )
    return results
