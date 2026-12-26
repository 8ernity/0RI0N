"""REST API endpoints for ORION – Multi-Agent Engineering Control Plane."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.control_plane.regression import (
    run_regression_check,
    trigger_regression_rechecks_for_commit,
)
from orion_api.control_plane.service import (
    evaluate_tribunal_decision,
    record_control_plane_audit,
    retrieve_project_memory_context,
    run_agent_step,
    run_independent_verification,
    save_task_history_to_geniffy,
    sync_default_agents,
    verify_agent_connection,
)
from orion_api.db.models import (
    AgentExecution,
    AgentRegistryEntry,
    ControlPlaneApproval,
    EngineeringTask,
    HistoricalFinding,
    MemoryConfiguration,
    MemorySyncEvent,
    RegressionCheck,
    User,
    VerificationRun,
)
from orion_api.db.session import get_db
from orion_contracts.models import UserRole
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/control-plane", tags=["control-plane"])


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------


def _agent_out(row: AgentRegistryEntry) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "name": row.name,
        "agent_type": row.agent_type,
        "adapter_kind": row.adapter_kind,
        "capabilities": row.capabilities_json or [],
        "metadata": row.metadata_json or {},
        "connection_status": row.connection_status,
        "verified": bool(row.verified),
        "availability": row.availability,
        "last_verified_at": row.last_verified_at.isoformat() if row.last_verified_at else None,
        "last_error": row.last_error,
    }


def _execution_out(row: AgentExecution) -> dict[str, Any]:
    return {
        "id": row.id,
        "task_id": row.task_id,
        "agent_id": row.agent_id,
        "agent_name": row.agent_name,
        "agent_type": row.agent_type,
        "role": row.role,
        "status": row.status,
        "raw_output": row.raw_output,
        "findings": row.findings_json or [],
        "verdict": row.verdict,
        "exit_code": row.exit_code,
        "duration_ms": row.duration_ms,
        "error_message": row.error_message,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _verification_out(row: VerificationRun) -> dict[str, Any]:
    return {
        "id": row.id,
        "task_id": row.task_id,
        "command": row.command,
        "working_dir": row.working_dir,
        "status": row.status,
        "exit_code": row.exit_code,
        "stdout": row.stdout,
        "stderr": row.stderr,
        "duration_ms": row.duration_ms,
        "executed_at": row.executed_at.isoformat() if row.executed_at else None,
    }


def _approval_out(row: ControlPlaneApproval) -> dict[str, Any]:
    return {
        "id": row.id,
        "task_id": row.task_id,
        "workspace_id": row.workspace_id,
        "action_type": row.action_type,
        "status": row.status,
        "proposed_changes": row.proposed_changes,
        "verification_status": row.verification_status,
        "requested_by": row.requested_by,
        "decided_by": row.decided_by,
        "decision_note": row.decision_note,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _task_out(row: EngineeringTask) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "repo_id": row.repo_id,
        "title": row.title,
        "description": row.description,
        "status": row.status,
        "assigned_agent_id": row.assigned_agent_id,
        "reviewer_agent_id": row.reviewer_agent_id,
        "memory_context": row.memory_context_json or [],
        "proposed_changes_summary": row.proposed_changes_summary,
        "consolidated_report": row.consolidated_report,
        "disagreement_detected": bool(row.disagreement_detected),
        "disagreement_summary": row.disagreement_summary,
        "geniffy_synced_at": row.geniffy_synced_at.isoformat() if row.geniffy_synced_at else None,
        "retry_count": row.retry_count,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def _resolve_workspace(
    workspace_id: str | None, user: User, db: AsyncSession
) -> str:
    ws_ids = await get_user_workspace_ids(user.id, db)
    if not ws_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No workspace access")
    target = workspace_id or sorted(ws_ids)[0]
    if target not in ws_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Workspace access denied")
    return target


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class RegisterAgentRequest(BaseModel):
    workspace_id: str | None = None
    name: str = Field(..., min_length=1, max_length=120)
    agent_type: str = Field(..., min_length=1, max_length=40)
    adapter_kind: str = Field(default="unavailable", max_length=40)
    capabilities: list[str] = Field(default_factory=list)


class CreateTaskRequest(BaseModel):
    workspace_id: str | None = None
    repo_id: str | None = None
    title: str = Field(..., min_length=2, max_length=255)
    description: str = Field(..., min_length=2)
    proposed_changes_summary: str | None = None


class RunAgentStepRequest(BaseModel):
    agent_id: str
    extra_instructions: str = ""
    submitted_output: str | None = None
    submitted_verdict: str | None = None


class VerifyCommandRequest(BaseModel):
    command: str = Field(..., min_length=2, max_length=500)


class RequestApprovalBody(BaseModel):
    action_type: str = Field(default="draft_pr", max_length=32)
    proposed_changes: str = ""


class DecideApprovalBody(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    decision_note: str | None = None


# ---------------------------------------------------------------------------
# Agent Registry Endpoints
# ---------------------------------------------------------------------------


@router.get("/agents")
async def list_agents(
    workspace_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    rows = (
        await db.execute(
            select(AgentRegistryEntry)
            .where(AgentRegistryEntry.workspace_id == ws_id)
            .order_by(AgentRegistryEntry.created_at)
        )
    ).scalars().all()
    if not rows:
        rows = await sync_default_agents(db, ws_id)
    return {"workspace_id": ws_id, "agents": [_agent_out(r) for r in rows]}


@router.post("/agents/discover")
async def discover_agents(
    workspace_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    await verify_workspace_access(ws_id, current_user, db, min_role=UserRole.MAINTAINER)
    rows = await sync_default_agents(db, ws_id)
    return {"workspace_id": ws_id, "agents": [_agent_out(r) for r in rows]}


@router.post("/agents", status_code=status.HTTP_201_CREATED)
async def register_agent(
    body: RegisterAgentRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(body.workspace_id, current_user, db)
    await verify_workspace_access(ws_id, current_user, db, min_role=UserRole.MAINTAINER)
    row = AgentRegistryEntry(
        id=str(uuid4()),
        workspace_id=ws_id,
        name=body.name.strip(),
        agent_type=body.agent_type.strip().lower(),
        adapter_kind=body.adapter_kind.strip().lower(),
        capabilities_json=body.capabilities,
        metadata_json={},
        connection_status="available_unverified",
        verified=False,
        availability="unknown",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _agent_out(row)


@router.post("/agents/{agent_id}/verify")
async def verify_agent(
    agent_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    row = await db.get(AgentRegistryEntry, agent_id)
    if not row:
        raise HTTPException(status_code=404, detail="Agent not found")
    await verify_workspace_access(row.workspace_id, current_user, db, min_role=UserRole.VIEWER)
    updated = await verify_agent_connection(db, row)
    return _agent_out(updated)


# ---------------------------------------------------------------------------
# Engineering Task Endpoints
# ---------------------------------------------------------------------------


@router.get("/tasks")
async def list_tasks(
    workspace_id: str | None = None,
    status_filter: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    stmt = select(EngineeringTask).where(EngineeringTask.workspace_id == ws_id)
    if status_filter:
        stmt = stmt.where(EngineeringTask.status == status_filter)
    stmt = stmt.order_by(desc(EngineeringTask.updated_at)).limit(100)
    rows = (await db.execute(stmt)).scalars().all()
    return {"workspace_id": ws_id, "tasks": [_task_out(r) for r in rows]}


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(
    body: CreateTaskRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(body.workspace_id, current_user, db)
    await verify_workspace_access(ws_id, current_user, db, min_role=UserRole.MAINTAINER)

    memory_context = await retrieve_project_memory_context(
        db, workspace_id=ws_id, repo_id=body.repo_id, query=f"{body.title} {body.description}"
    )

    task = EngineeringTask(
        id=str(uuid4()),
        workspace_id=ws_id,
        repo_id=body.repo_id,
        title=body.title.strip(),
        description=body.description.strip(),
        status="pending",
        memory_context_json=memory_context,
        proposed_changes_summary=body.proposed_changes_summary,
        created_by=current_user.email or current_user.display_name,
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return _task_out(task)


@router.get("/tasks/{task_id}")
async def get_task_detail(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await db.get(EngineeringTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Engineering task not found")
    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.VIEWER)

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
            .order_by(desc(VerificationRun.created_at))
        )
    ).scalars().all()
    approvals = (
        await db.execute(
            select(ControlPlaneApproval)
            .where(ControlPlaneApproval.task_id == task.id)
            .order_by(desc(ControlPlaneApproval.created_at))
        )
    ).scalars().all()
    decision = evaluate_tribunal_decision(task, list(executions), list(reversed(list(verifications))))

    return {
        "task": _task_out(task),
        "executions": [_execution_out(e) for e in executions],
        "verifications": [_verification_out(v) for v in verifications],
        "approvals": [_approval_out(a) for a in approvals],
        "decision": decision,
    }


@router.post("/tasks/{task_id}/investigate")
async def run_investigation(
    task_id: str,
    body: RunAgentStepRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await db.get(EngineeringTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Engineering task not found")
    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)

    agent = await db.get(AgentRegistryEntry, body.agent_id)
    if not agent or agent.workspace_id != task.workspace_id:
        raise HTTPException(status_code=404, detail="Agent not found in workspace")

    execution = await run_agent_step(
        db,
        task=task,
        agent=agent,
        role="investigator",
        extra_instructions=body.extra_instructions,
        submitted_output=body.submitted_output,
        submitted_verdict=body.submitted_verdict,
    )
    await db.refresh(task)
    return {"task": _task_out(task), "execution": _execution_out(execution)}


@router.post("/tasks/{task_id}/review")
async def run_review(
    task_id: str,
    body: RunAgentStepRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await db.get(EngineeringTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Engineering task not found")
    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)

    agent = await db.get(AgentRegistryEntry, body.agent_id)
    if not agent or agent.workspace_id != task.workspace_id:
        raise HTTPException(status_code=404, detail="Reviewer agent not found in workspace")

    try:
        execution = await run_agent_step(
            db,
            task=task,
            agent=agent,
            role="reviewer",
            extra_instructions=body.extra_instructions,
            submitted_output=body.submitted_output,
            submitted_verdict=body.submitted_verdict,
            blind_review=True,
            require_independent=True,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    await record_control_plane_audit(
        db,
        workspace_id=task.workspace_id,
        actor=current_user.email or current_user.display_name,
        action="control_plane.review",
        resource_type="engineering_task",
        resource_id=task.id,
        details={"agent": agent.name, "verdict": execution.verdict or ""},
    )
    await db.commit()
    await db.refresh(task)
    return {"task": _task_out(task), "execution": _execution_out(execution)}


@router.post("/tasks/{task_id}/verify")
async def verify_task(
    task_id: str,
    body: VerifyCommandRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await db.get(EngineeringTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Engineering task not found")
    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)

    run = await run_independent_verification(db, task=task, command=body.command)
    return {"verification": _verification_out(run)}


@router.post("/tasks/{task_id}/retry")
async def retry_task(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await db.get(EngineeringTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Engineering task not found")
    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)
    task.retry_count += 1
    task.status = "pending"
    task.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(task)
    return _task_out(task)


@router.post("/tasks/{task_id}/approvals", status_code=status.HTTP_201_CREATED)
async def request_approval(
    task_id: str,
    body: RequestApprovalBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await db.get(EngineeringTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Engineering task not found")
    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)

    latest_v = (
        await db.execute(
            select(VerificationRun)
            .where(VerificationRun.task_id == task.id)
            .order_by(desc(VerificationRun.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    approval = ControlPlaneApproval(
        id=str(uuid4()),
        task_id=task.id,
        workspace_id=task.workspace_id,
        action_type=body.action_type,
        status="pending",
        proposed_changes=body.proposed_changes or task.proposed_changes_summary or task.title,
        verification_status=latest_v.status if latest_v else "NOT_RUN",
        requested_by=current_user.email or current_user.display_name,
    )
    task.status = "awaiting_approval"
    task.updated_at = datetime.utcnow()
    db.add(approval)
    await db.commit()
    await db.refresh(approval)
    return _approval_out(approval)


@router.post("/tasks/{task_id}/sync-memory")
async def sync_task_memory(
    task_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = await db.get(EngineeringTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Engineering task not found")
    await verify_workspace_access(task.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)
    return await save_task_history_to_geniffy(db, task=task, user_id=current_user.id)


# ---------------------------------------------------------------------------
# Approval Queue & Timeline Endpoints
# ---------------------------------------------------------------------------


@router.get("/approvals")
async def list_approvals(
    workspace_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    rows = (
        await db.execute(
            select(ControlPlaneApproval)
            .where(ControlPlaneApproval.workspace_id == ws_id)
            .order_by(desc(ControlPlaneApproval.created_at))
            .limit(50)
        )
    ).scalars().all()
    return {"workspace_id": ws_id, "approvals": [_approval_out(r) for r in rows]}


@router.post("/approvals/{approval_id}/decision")
async def decide_approval(
    approval_id: str,
    body: DecideApprovalBody,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    approval = await db.get(ControlPlaneApproval, approval_id)
    if not approval:
        raise HTTPException(status_code=404, detail="Approval not found")
    await verify_workspace_access(approval.workspace_id, current_user, db, min_role=UserRole.ADMIN)

    approval.status = body.decision
    approval.decision_note = body.decision_note
    approval.decided_by = current_user.email or current_user.display_name
    approval.decided_at = datetime.utcnow()

    task = await db.get(EngineeringTask, approval.task_id)
    if task:
        task.status = "completed" if body.decision == "approved" else "failed"
        task.updated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(approval)
    return _approval_out(approval)


@router.get("/timeline")
async def get_timeline(
    workspace_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    exec_rows = (
        await db.execute(
            select(AgentExecution)
            .join(EngineeringTask, AgentExecution.task_id == EngineeringTask.id)
            .where(EngineeringTask.workspace_id == ws_id)
            .order_by(desc(AgentExecution.created_at))
            .limit(30)
        )
    ).scalars().all()
    ver_rows = (
        await db.execute(
            select(VerificationRun)
            .join(EngineeringTask, VerificationRun.task_id == EngineeringTask.id)
            .where(EngineeringTask.workspace_id == ws_id)
            .order_by(desc(VerificationRun.created_at))
            .limit(20)
        )
    ).scalars().all()

    events: list[dict[str, Any]] = []
    for e in exec_rows:
        events.append(
            {
                "kind": "agent_execution",
                "id": e.id,
                "task_id": e.task_id,
                "title": f"{e.agent_name} ({e.role}) — {e.status}",
                "status": e.status,
                "verdict": e.verdict,
                "timestamp": e.created_at.isoformat() if e.created_at else None,
            }
        )
    for v in ver_rows:
        events.append(
            {
                "kind": "verification",
                "id": v.id,
                "task_id": v.task_id,
                "title": f"Verification: {v.command} -> {v.status}",
                "status": v.status,
                "verdict": None,
                "timestamp": v.created_at.isoformat() if v.created_at else None,
            }
        )
    events.sort(key=lambda item: item.get("timestamp") or "", reverse=True)
    return {"workspace_id": ws_id, "events": events[:40]}


# ---------------------------------------------------------------------------
# Shared Engineering Memory Summary (Geniffy Project Space Only)
# ---------------------------------------------------------------------------


@router.get("/memory/summary")
async def get_shared_memory_summary(
    workspace_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return repository-scoped Geniffy memory status, investigations, failures, and solutions."""
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    configs = (
        await db.execute(
            select(MemoryConfiguration)
            .where(
                MemoryConfiguration.scope == "repository",
                MemoryConfiguration.workspace_id == ws_id,
            )
            .limit(10)
        )
    ).scalars().all()
    events = (
        await db.execute(
            select(MemorySyncEvent)
            .where(
                MemorySyncEvent.scope == "repository",
                MemorySyncEvent.workspace_id == ws_id,
            )
            .order_by(desc(MemorySyncEvent.created_at))
            .limit(40)
        )
    ).scalars().all()

    investigations: list[dict[str, Any]] = []
    failed_approaches: list[dict[str, Any]] = []
    verified_solutions: list[dict[str, Any]] = []

    for ev in events:
        labels = ev.labels_json if isinstance(ev.labels_json, dict) else {}
        item = {
            "id": ev.id,
            "title": ev.title,
            "event_type": ev.event_type,
            "repo_id": ev.repo_id,
            "space_id": ev.space_id,
            "status": ev.status,
            "agent_source": labels.get("agent_source", "orion"),
            "verification_status": labels.get("verification_status", "hypothesis"),
            "superseded": bool(labels.get("superseded", False)),
            "summary": (ev.sanitized_text or "")[:300],
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
        }
        if labels.get("memory_kind") == "verified_solution" or item["verification_status"] == "verified":
            verified_solutions.append(item)
        else:
            investigations.append(item)
        if labels.get("has_failed_approaches"):
            failed_approaches.append(item)

    return {
        "workspace_id": ws_id,
        "scope_enforced": "repository",
        "personal_memory_fallback": False,
        "connected_spaces": [
            {
                "space_id": c.space_id,
                "repo_id": c.repo_id,
                "enabled": bool(c.enabled),
            }
            for c in configs
        ],
        "counts": {
            "total": len(events),
            "investigations": len(investigations),
            "failed_approaches": len(failed_approaches),
            "verified_solutions": len(verified_solutions),
        },
        "investigations": investigations[:20],
        "failed_approaches": failed_approaches[:20],
        "verified_solutions": verified_solutions[:20],
    }


# ---------------------------------------------------------------------------
# Longitudinal Regression Intelligence Endpoints
# ---------------------------------------------------------------------------


class CreateHistoricalFindingRequest(BaseModel):
    workspace_id: str | None = None
    repo_id: str | None = None
    source_task_id: str | None = None
    finding_type: str = Field(default="fixed_bug", max_length=40)
    title: str = Field(..., min_length=2, max_length=255)
    description: str = Field(default="")
    branch: str = Field(default="main", max_length=120)
    commit_sha: str | None = Field(default=None, max_length=40)
    fixed_commit_sha: str | None = Field(default=None, max_length=40)
    affected_files: list[str] = Field(default_factory=list)
    severity: str = Field(default="medium", max_length=20)
    classification: str = Field(default="RESOLVED", max_length=24)
    resolution_summary: str | None = None
    reproduction_command: str | None = None


class RecheckFindingRequest(BaseModel):
    command: str | None = None
    commit_sha: str | None = None
    branch: str | None = None


class CommitTriggerRequest(BaseModel):
    workspace_id: str | None = None
    repo_id: str | None = None
    commit_sha: str = Field(..., min_length=4, max_length=40)
    branch: str = Field(default="main", max_length=120)
    changed_files: list[str] = Field(default_factory=list)
    trigger: str = Field(default="github_commit", max_length=40)


def _finding_out(row: HistoricalFinding) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "repo_id": row.repo_id,
        "source_task_id": row.source_task_id,
        "finding_type": row.finding_type,
        "title": row.title,
        "description": row.description,
        "branch": row.branch,
        "commit_sha": row.commit_sha,
        "fixed_commit_sha": row.fixed_commit_sha,
        "affected_files": row.affected_files_json or [],
        "severity": row.severity,
        "classification": row.classification,
        "resolution_summary": row.resolution_summary,
        "reproduction_command": row.reproduction_command,
        "evidence_ref": row.evidence_ref,
        "last_checked_commit_sha": row.last_checked_commit_sha,
        "last_checked_at": row.last_checked_at.isoformat() if row.last_checked_at else None,
        "recurrence_count": int(row.recurrence_count or 0),
        "created_by": row.created_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _check_out(row: RegressionCheck) -> dict[str, Any]:
    return {
        "id": row.id,
        "finding_id": row.finding_id,
        "commit_sha": row.commit_sha,
        "branch": row.branch,
        "trigger": row.trigger,
        "command": row.command,
        "tool_version": row.tool_version,
        "check_status": row.check_status,
        "classification": row.classification,
        "explanation": row.explanation,
        "exit_code": row.exit_code,
        "stdout": row.stdout,
        "stderr": row.stderr,
        "duration_ms": row.duration_ms,
        "artifact_ref": row.artifact_ref,
        "executed_at": row.executed_at.isoformat() if row.executed_at else None,
    }


@router.get("/regressions")
async def list_regressions(
    workspace_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    findings = (
        await db.execute(
            select(HistoricalFinding)
            .where(HistoricalFinding.workspace_id == ws_id)
            .order_by(desc(HistoricalFinding.updated_at))
            .limit(50)
        )
    ).scalars().all()
    checks = (
        await db.execute(
            select(RegressionCheck)
            .where(RegressionCheck.workspace_id == ws_id)
            .order_by(desc(RegressionCheck.created_at))
            .limit(40)
        )
    ).scalars().all()
    return {
        "workspace_id": ws_id,
        "findings": [_finding_out(f) for f in findings],
        "checks": [_check_out(c) for c in checks],
    }


@router.post("/regressions", status_code=status.HTTP_201_CREATED)
async def create_historical_finding(
    body: CreateHistoricalFindingRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(body.workspace_id, current_user, db)
    await verify_workspace_access(ws_id, current_user, db, min_role=UserRole.MAINTAINER)

    finding = HistoricalFinding(
        id=str(uuid4()),
        workspace_id=ws_id,
        repo_id=body.repo_id,
        source_task_id=body.source_task_id,
        finding_type=body.finding_type,
        title=body.title.strip(),
        description=body.description.strip(),
        branch=body.branch,
        commit_sha=body.commit_sha,
        fixed_commit_sha=body.fixed_commit_sha,
        affected_files_json=body.affected_files,
        severity=body.severity,
        classification=body.classification.upper(),
        resolution_summary=body.resolution_summary,
        reproduction_command=body.reproduction_command,
        created_by=current_user.email or current_user.display_name,
    )
    db.add(finding)
    await record_control_plane_audit(
        db,
        workspace_id=ws_id,
        actor=current_user.email or current_user.display_name,
        action="regression.finding_registered",
        resource_type="historical_finding",
        resource_id=finding.id,
        details={"title": finding.title, "finding_type": finding.finding_type},
    )
    await db.commit()
    await db.refresh(finding)
    return _finding_out(finding)


@router.post("/regressions/{finding_id}/recheck")
async def recheck_historical_finding(
    finding_id: str,
    body: RecheckFindingRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    finding = await db.get(HistoricalFinding, finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Historical finding not found")
    await verify_workspace_access(finding.workspace_id, current_user, db, min_role=UserRole.MAINTAINER)

    check = await run_regression_check(
        db,
        finding=finding,
        command=body.command,
        commit_sha=body.commit_sha,
        branch=body.branch,
        trigger="manual",
    )
    await db.refresh(finding)
    return {"finding": _finding_out(finding), "check": _check_out(check)}


@router.post("/regressions/commit-trigger")
async def trigger_regressions_on_commit(
    body: CommitTriggerRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(body.workspace_id, current_user, db)
    await verify_workspace_access(ws_id, current_user, db, min_role=UserRole.MAINTAINER)

    results = await trigger_regression_rechecks_for_commit(
        db,
        workspace_id=ws_id,
        repo_id=body.repo_id,
        commit_sha=body.commit_sha,
        branch=body.branch,
        changed_files=body.changed_files,
        trigger=body.trigger,
    )
    return {"workspace_id": ws_id, "commit_sha": body.commit_sha, "rechecks": results}
