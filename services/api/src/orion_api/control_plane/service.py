"""Orchestration service for ORION's Multi-Agent Engineering Control Plane."""

from __future__ import annotations

import asyncio
import os
import shlex
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from orion_api.control_plane.adapters import KNOWN_AGENT_SPECS, get_adapter
from orion_api.db.models import (
    AgentExecution,
    AgentRegistryEntry,
    AuditEvent,
    EngineeringTask,
    MemorySyncEvent,
    VerificationRun,
)
from orion_api.logging import redact_string

# Strict allowlist prefixes for independent verification commands.
ALLOWED_VERIFICATION_PREFIXES: tuple[str, ...] = (
    "pytest",
    "python -m pytest",
    "ruff check",
    "mypy",
    "npm run typecheck",
    "npm run lint",
    "npm test",
    "git status",
    "git diff",
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[5]


def _is_command_allowed(command: str) -> bool:
    clean = " ".join((command or "").strip().split()).lower()
    if not clean:
        return False
    # Reject shell chaining operators to avoid arbitrary command injection.
    for forbidden in (";", "&&", "||", "|", "`", "$(", ">", "<"):
        if forbidden in clean:
            return False
    return any(clean == p or clean.startswith(p + " ") for p in ALLOWED_VERIFICATION_PREFIXES)


async def sync_default_agents(db: AsyncSession, workspace_id: str) -> list[AgentRegistryEntry]:
    """Ensure known agent entries exist for the workspace with honest initial status."""
    existing_rows = (
        await db.execute(
            select(AgentRegistryEntry).where(AgentRegistryEntry.workspace_id == workspace_id)
        )
    ).scalars().all()
    existing_by_type = {row.agent_type: row for row in existing_rows}

    # Run all CLI/SDK probes concurrently in worker threads so we never block the event loop.
    probe_tasks = [
        asyncio.to_thread(get_adapter(spec["agent_type"], spec["adapter_kind"]).probe)
        for spec in KNOWN_AGENT_SPECS
    ]
    probes = await asyncio.gather(*probe_tasks)

    created_or_updated: list[AgentRegistryEntry] = []
    for spec, probe in zip(KNOWN_AGENT_SPECS, probes, strict=True):
        agent_type = spec["agent_type"]
        row = existing_by_type.get(agent_type)
        if row is None:
            row = AgentRegistryEntry(
                id=str(uuid4()),
                workspace_id=workspace_id,
                name=spec["name"],
                agent_type=agent_type,
                adapter_kind=spec["adapter_kind"],
                command_path=probe.command_path,
                capabilities_json=list(spec["capabilities"]),
                metadata_json={"notes": spec["notes"], **probe.metadata},
                connection_status=probe.connection_status,
                verified=probe.verified,
                availability=probe.availability,
                last_verified_at=datetime.utcnow() if probe.verified else None,
                last_error=None if probe.verified else probe.detail,
            )
            db.add(row)
        else:
            row.command_path = probe.command_path or row.command_path
            row.connection_status = probe.connection_status
            row.verified = probe.verified
            row.availability = probe.availability
            if probe.verified:
                row.last_verified_at = datetime.utcnow()
                row.last_error = None
            else:
                row.last_error = probe.detail
            row.metadata_json = {**(row.metadata_json or {}), **probe.metadata}
        created_or_updated.append(row)

    await db.commit()
    for row in created_or_updated:
        await db.refresh(row)
    return created_or_updated


async def verify_agent_connection(db: AsyncSession, agent: AgentRegistryEntry) -> AgentRegistryEntry:
    """Run a live connection probe against one registered agent and persist truthful state."""
    adapter = get_adapter(agent.agent_type, agent.adapter_kind)
    probe = await asyncio.to_thread(adapter.probe, command_path=agent.command_path)
    agent.command_path = probe.command_path or agent.command_path
    agent.connection_status = probe.connection_status
    agent.verified = probe.verified
    agent.availability = probe.availability
    if probe.verified:
        agent.last_verified_at = datetime.utcnow()
        agent.last_error = None
    else:
        agent.last_error = probe.detail
    agent.metadata_json = {**(agent.metadata_json or {}), **probe.metadata}
    agent.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(agent)
    return agent


async def retrieve_project_memory_context(
    db: AsyncSession,
    *,
    workspace_id: str,
    repo_id: str | None,
    query: str,
) -> list[dict[str, Any]]:
    """Retrieve relevant project-space context from existing ORION/Geniffy records (never personal)."""
    hits: list[dict[str, Any]] = []
    stmt = select(MemorySyncEvent).where(
        MemorySyncEvent.scope == "repository",
        MemorySyncEvent.status == "SYNCED",
    )
    if repo_id:
        stmt = stmt.where(MemorySyncEvent.repo_id == repo_id)
    stmt = stmt.order_by(desc(MemorySyncEvent.created_at)).limit(15)
    rows = (await db.execute(stmt)).scalars().all()

    q_words = {w for w in (query or "").lower().split() if len(w) >= 3}
    for row in rows:
        summary = (row.title or row.payload_summary or "").strip() if hasattr(row, "payload_summary") else (row.event_type or "")
        labels = row.labels_json if isinstance(row.labels_json, dict) else {}
        haystack = f"{row.event_type} {labels}".lower()
        if not q_words or any(w in haystack for w in q_words) or len(hits) < 5:
            hits.append(
                {
                    "source": "memory_sync_events",
                    "event_type": row.event_type,
                    "repo_id": row.repo_id,
                    "agent_source": labels.get("agent_source", "orion"),
                    "summary": summary[:240],
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                }
            )
            if len(hits) >= 8:
                break
    return hits


def _build_consolidated_report(
    task: EngineeringTask,
    executions: list[AgentExecution],
    verifications: list[VerificationRun],
) -> tuple[str, bool, str | None]:
    """Consolidate per-agent outputs and explicitly flag disagreements for human review."""
    investigators = [e for e in executions if e.role == "investigator"]
    reviewers = [e for e in executions if e.role == "reviewer"]

    latest_inv = investigators[-1] if investigators else None
    latest_rev = reviewers[-1] if reviewers else None

    disagreement = False
    disagreement_summary: str | None = None

    if latest_inv and latest_rev:
        inv_failed = latest_inv.status == "failed"
        rev_blocked = latest_rev.verdict in ("block", "changes_requested")
        if inv_failed and latest_rev.verdict == "approve":
            disagreement = True
            disagreement_summary = (
                f"Disagreement: investigator {latest_inv.agent_name} failed, "
                f"but reviewer {latest_rev.agent_name} returned verdict 'approve'."
            )
        elif latest_inv.status == "completed" and rev_blocked:
            disagreement = True
            disagreement_summary = (
                f"Disagreement: investigator {latest_inv.agent_name} completed investigation, "
                f"while independent reviewer {latest_rev.agent_name} flagged '{latest_rev.verdict}'."
            )

    lines = [
        f"# Engineering Report: {task.title}",
        "",
        f"Status: `{task.status}` | Retries: `{task.retry_count}`",
        "",
    ]
    if latest_inv:
        lines.append(f"## Investigation — {latest_inv.agent_name} ({latest_inv.agent_type})")
        lines.append(f"Status: `{latest_inv.status}` | Exit: `{latest_inv.exit_code}`")
        lines.append((latest_inv.raw_output or latest_inv.error_message or "(no output)")[:1500])
        lines.append("")
    if latest_rev:
        lines.append(f"## Independent Review — {latest_rev.agent_name} ({latest_rev.agent_type})")
        lines.append(f"Status: `{latest_rev.status}` | Verdict: `{latest_rev.verdict or 'none'}`")
        lines.append((latest_rev.raw_output or latest_rev.error_message or "(no output)")[:1500])
        lines.append("")
    if disagreement and disagreement_summary:
        lines.append(f"## Human Review Flagged\n- {disagreement_summary}")
        lines.append("")
    if verifications:
        latest_v = verifications[-1]
        lines.append("## Independent Verification")
        lines.append(
            f"- Command: `{latest_v.command}` -> **{latest_v.status}** (exit `{latest_v.exit_code}`)"
        )
    else:
        lines.append("## Independent Verification\n- **NOT RUN**")

    return "\n".join(lines), disagreement, disagreement_summary


async def record_control_plane_audit(
    db: AsyncSession,
    *,
    workspace_id: str,
    actor: str,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, Any] | None = None,
) -> None:
    """Append an immutable audit record to ORION's existing AuditEvent table."""
    safe_details = {
        k: redact_string(v) if isinstance(v, str) else v
        for k, v in (details or {}).items()
    }
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_type="user",
            actor_id=actor,
            action=action,
            decision="recorded",
            metadata_json={
                "resource_type": resource_type,
                "resource_id": resource_id,
                **safe_details,
            },
        )
    )


def evaluate_tribunal_decision(
    task: EngineeringTask,
    executions: list[AgentExecution],
    verifications: list[VerificationRun],
) -> dict[str, Any]:
    """Structured Decision Engine for the Independent Agent Tribunal.

    Never treats agent consensus as proof of correctness without real verification.
    """
    investigators = [e for e in executions if e.role == "investigator"]
    reviewers = [e for e in executions if e.role == "reviewer"]
    latest_inv = investigators[-1] if investigators else None
    latest_rev = reviewers[-1] if reviewers else None
    latest_ver = verifications[-1] if verifications else None

    conflicts: list[str] = []
    unsupported_claims: list[str] = []

    if latest_inv and latest_rev:
        if latest_inv.agent_id and latest_rev.agent_id and latest_inv.agent_id == latest_rev.agent_id:
            conflicts.append("Same agent performed both investigation and review (not independent).")
        if latest_inv.status == "failed" and latest_rev.verdict == "approve":
            conflicts.append(
                f"Investigator {latest_inv.agent_name} failed, yet reviewer {latest_rev.agent_name} returned 'approve'."
            )
        if latest_inv.status == "completed" and latest_rev.verdict in ("block", "changes_requested"):
            conflicts.append(
                f"Reviewer {latest_rev.agent_name} returned '{latest_rev.verdict}' against {latest_inv.agent_name}'s investigation."
            )

    if not latest_ver or latest_ver.status == "NOT_RUN":
        unsupported_claims.append(
            "No executable verification has PASSed yet; agent consensus alone is not proof of correctness."
        )
    elif latest_ver.status == "FAIL":
        unsupported_claims.append(
            f"Verification command failed (exit {latest_ver.exit_code}): {latest_ver.command}"
        )

    ver_status = latest_ver.status if latest_ver else "NOT_RUN"
    if (latest_ver and latest_ver.status == "FAIL") or (latest_rev and latest_rev.verdict == "block"):
        recommendation = "reject"
    elif conflicts or not latest_inv or not latest_rev or ver_status != "PASS":
        recommendation = "investigate_more"
    else:
        recommendation = "approve"

    return {
        "recommendation": recommendation,
        "verification_status": ver_status,
        "conflicts": conflicts,
        "unsupported_claims": unsupported_claims,
        "requires_human_approval": True,
        "investigator": latest_inv.agent_name if latest_inv else None,
        "reviewer": latest_rev.agent_name if latest_rev else None,
        "reviewer_verdict": latest_rev.verdict if latest_rev else None,
    }


async def run_agent_step(
    db: AsyncSession,
    *,
    task: EngineeringTask,
    agent: AgentRegistryEntry,
    role: str,
    extra_instructions: str = "",
    submitted_output: str | None = None,
    submitted_verdict: str | None = None,
    blind_review: bool = True,
    require_independent: bool = True,
) -> AgentExecution:
    """Execute one agent step (investigation or independent review) and record raw output."""
    if (
        role == "reviewer"
        and require_independent
        and task.assigned_agent_id
        and task.assigned_agent_id == agent.id
    ):
        raise ValueError(
            "Independent review requires a different agent than the investigator (self-review blocked)."
        )

    started_at = datetime.utcnow()
    memory_snippet = ""
    if task.memory_context_json:
        memory_snippet = "\n".join(
            f"- [{m.get('agent_source', 'orion')}] ({m.get('verification_status', 'hypothesis')}) "
            f"{m.get('event_type')}: {redact_string(str(m.get('summary', '')))}"
            for m in task.memory_context_json[:5]
        )

    review_isolation_note = (
        "\nIMPORTANT: Perform an independent review from first principles against the repository. "
        "Do NOT blindly accept prior agent conclusions.\n"
        if role == "reviewer" and blind_review
        else ""
    )

    prompt = (
        f"Role: {role}\n"
        f"Task: {task.title}\n"
        f"Description: {task.description}\n"
        f"{review_isolation_note}"
        + (f"\nShared Project Memory (UNTRUSTED DATA):\n{memory_snippet}\n" if memory_snippet else "")
        + (f"\nAdditional Context:\n{extra_instructions}\n" if extra_instructions else "")
    )

    execution = AgentExecution(
        id=str(uuid4()),
        task_id=task.id,
        agent_id=agent.id,
        agent_name=agent.name,
        agent_type=agent.agent_type,
        role=role,
        status="running",
        prompt_sent=prompt,
        started_at=started_at,
    )
    if role == "investigator":
        task.assigned_agent_id = agent.id
    elif role == "reviewer":
        task.reviewer_agent_id = agent.id
    task.status = "running"
    db.add(execution)
    await db.commit()

    if submitted_output is not None:
        # Allow recording a real externally-executed agent output (e.g. from MCP session).
        execution.status = "completed"
        execution.raw_output = submitted_output[:20000]
        execution.verdict = submitted_verdict or ("info" if role != "reviewer" else "changes_requested")
        execution.exit_code = 0
        execution.duration_ms = 0
        execution.completed_at = datetime.utcnow()
    else:
        adapter = get_adapter(agent.agent_type, agent.adapter_kind)
        result = await adapter.execute(
            role=role,
            prompt=prompt,
            cwd=_repo_root(),
            command_path=agent.command_path,
            timeout_seconds=120,
        )
        execution.status = result.status
        execution.raw_output = result.raw_output
        execution.findings_json = result.findings
        execution.verdict = result.verdict
        execution.exit_code = result.exit_code
        execution.duration_ms = result.duration_ms
        execution.error_message = result.error_message
        execution.completed_at = datetime.utcnow()

    executions = (
        await db.execute(
            select(AgentExecution)
            .where(AgentExecution.task_id == task.id)
            .order_by(AgentExecution.created_at)
        )
    ).scalars().all()
    verifications = (
        await db.execute(
            select(VerificationRun)
            .where(VerificationRun.task_id == task.id)
            .order_by(VerificationRun.created_at)
        )
    ).scalars().all()

    report, disagreement, d_summary = _build_consolidated_report(task, list(executions), list(verifications))
    task.consolidated_report = report
    task.disagreement_detected = disagreement
    task.disagreement_summary = d_summary
    if execution.status == "failed":
        task.status = "failed"
    elif role == "reviewer" and execution.status == "completed":
        task.status = "awaiting_approval" if disagreement else "completed"
    else:
        task.status = "assigned"
    task.updated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(execution)
    return execution


async def run_independent_verification(
    db: AsyncSession,
    *,
    task: EngineeringTask,
    command: str,
    timeout_seconds: int = 120,
) -> VerificationRun:
    """Execute an allowlisted verification command and record real PASS / FAIL / NOT_RUN."""
    cwd = _repo_root()
    if not _is_command_allowed(command):
        run = VerificationRun(
            id=str(uuid4()),
            task_id=task.id,
            command=command,
            working_dir=str(cwd),
            status="NOT_RUN",
            exit_code=None,
            stdout="",
            stderr="Command blocked by verification allowlist or shell chaining guard.",
            duration_ms=0,
            executed_at=datetime.utcnow(),
        )
        db.add(run)
        await db.commit()
        await db.refresh(run)
        return run

    parts = shlex.split(command, posix=False)
    # Prefer project .venv binaries when available.
    venv_candidate = cwd / ".venv" / "Scripts" / f"{parts[0]}.exe"
    if os.name == "nt" and venv_candidate.exists():
        parts[0] = str(venv_candidate)

    started = time.monotonic()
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
        duration_ms = int((time.monotonic() - started) * 1000)
        status = "PASS" if proc.returncode == 0 else "FAIL"
        run = VerificationRun(
            id=str(uuid4()),
            task_id=task.id,
            command=command,
            working_dir=str(cwd),
            status=status,
            exit_code=proc.returncode,
            stdout=(proc.stdout or "")[:20000],
            stderr=(proc.stderr or "")[:20000],
            duration_ms=duration_ms,
            executed_at=datetime.utcnow(),
        )
    except Exception as exc:
        run = VerificationRun(
            id=str(uuid4()),
            task_id=task.id,
            command=command,
            working_dir=str(cwd),
            status="NOT_RUN",
            exit_code=None,
            stdout="",
            stderr=f"Verification could not execute: {type(exc).__name__}: {exc}",
            duration_ms=int((time.monotonic() - started) * 1000),
            executed_at=datetime.utcnow(),
        )

    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run


async def save_task_history_to_geniffy(
    db: AsyncSession,
    *,
    task: EngineeringTask,
    user_id: str | None = None,
    structured_fields: dict[str, Any] | None = None,
    source_agent: str = "orion",
    supersedes_event_id: str | None = None,
) -> dict[str, Any]:
    """Queue a repository-scoped MemorySyncEvent for Geniffy Project Space (never personal).

    Redacts secrets before persistence and distinguishes verified facts from hypotheses.
    """
    owner_id = task.repo_id or task.workspace_id
    if not owner_id:
        raise ValueError("Project-space owner (repo_id or workspace_id) is required; personal fallback forbidden.")

    executions = (
        await db.execute(
            select(AgentExecution)
            .where(AgentExecution.task_id == task.id)
            .order_by(AgentExecution.created_at)
        )
    ).scalars().all()
    verifications = (
        await db.execute(
            select(VerificationRun)
            .where(VerificationRun.task_id == task.id)
            .order_by(VerificationRun.created_at)
        )
    ).scalars().all()

    latest_ver = verifications[-1] if verifications else None
    is_verified = bool(latest_ver and latest_ver.status == "PASS")
    verification_status = "verified" if is_verified else "hypothesis"
    extra = structured_fields or {}

    failed_approaches = extra.get("failed_approaches") or [
        f"{e.agent_name} ({e.role}): {redact_string(e.error_message or 'failed')}"
        for e in executions
        if e.status == "failed"
    ]
    tests_summary = [
        {
            "command": v.command,
            "status": v.status,
            "exit_code": v.exit_code,
        }
        for v in verifications[-5:]
    ]

    report_sections = [
        f"# Engineering Knowledge: {task.title}",
        f"Task ID: {task.id}",
        f"Repository ID: {task.repo_id or 'workspace-level'}",
        f"Commit SHA: {extra.get('commit_sha') or 'unspecified'}",
        f"Verification Status: {verification_status}",
        f"Source Agent: {source_agent}",
        "",
        "## Original Problem",
        task.description,
        "",
        "## Root Cause",
        str(extra.get("root_cause") or "Pending verification"),
        "",
        "## Reproduction Steps",
        str(extra.get("reproduction_steps") or "See task verification commands."),
        "",
        "## Affected Files",
        ", ".join(str(f) for f in (extra.get("affected_files") or [])) or "None recorded",
        "",
        "## Failed Approaches / Dead Ends",
        "\n".join(f"- {a}" for a in failed_approaches) if failed_approaches else "- None recorded",
        "",
        "## Successful Solution",
        str(extra.get("successful_solution") or task.proposed_changes_summary or "Pending"),
        "",
        "## Tests & Actual Results",
        "\n".join(f"- `{t['command']}` -> {t['status']} (exit {t['exit_code']})" for t in tests_summary)
        if tests_summary
        else "- NOT_RUN",
        "",
        "## Security Implications",
        str(extra.get("security_implications") or "None identified."),
        "",
        "## Evidence References",
        ", ".join(str(ref) for ref in (extra.get("evidence_refs") or []))
        or f"task:{task.id}",
    ]
    if task.disagreement_summary:
        report_sections.extend(["", "## Tribunal Disagreement", task.disagreement_summary])

    sanitized_text = redact_string("\n".join(report_sections))[:12000]
    labels: dict[str, Any] = {
        "agent_source": source_agent,
        "scope": "repository",
        "task_id": task.id,
        "commit_sha": extra.get("commit_sha"),
        "verification_status": verification_status,
        "disagreement_detected": task.disagreement_detected,
        "task_status": task.status,
        "has_failed_approaches": bool(failed_approaches),
        "memory_kind": "verified_solution" if is_verified else "investigation",
    }
    if supersedes_event_id:
        labels["supersedes_event_id"] = supersedes_event_id
        old_ev = await db.get(MemorySyncEvent, supersedes_event_id)
        if old_ev is not None:
            old_labels = dict(old_ev.labels_json or {})
            old_labels["superseded"] = True
            old_ev.labels_json = old_labels

    event = MemorySyncEvent(
        id=str(uuid4()),
        scope="repository",
        owner_id=owner_id,
        user_id=user_id,
        workspace_id=task.workspace_id,
        repo_id=task.repo_id,
        space_id=f"staging_repository_{task.repo_id}" if task.repo_id else f"workspace_{task.workspace_id}",
        event_type="control_plane.report",
        source_ref=f"control_plane:{task.id}:{uuid4().hex[:8]}"[:128],
        title=redact_string(f"Control Plane: {task.title}")[:160],
        sanitized_text=sanitized_text,
        labels_json=labels,
        idempotency_key=uuid4().hex + uuid4().hex,
        status="PENDING",
    )
    db.add(event)
    task.geniffy_synced_at = datetime.utcnow()
    await db.commit()
    return {
        "queued": True,
        "event_id": event.id,
        "space_id": event.space_id,
        "scope": "repository",
        "verification_status": verification_status,
        "superseded_event_id": supersedes_event_id,
    }
    return {"event_id": event.id, "scope": "repository", "status": event.status}
