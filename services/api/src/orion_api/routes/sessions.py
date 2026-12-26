"""API routes for interactive developer sessions and conversation messages."""

import asyncio
import contextlib
import json
import logging
import re
import time
from collections.abc import AsyncGenerator
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import Response, StreamingResponse
from orion_api.auth.crypto import decrypt_token
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.config import get_settings
from orion_api.db.models import (
    AuditEvent,
    ChatSchedule,
    Installation,
    Message,
    MessageAttachment,
    Repository,
    Session,
    User,
    UserPreference,
    VulnerabilityFinding,
    WorkspacePreference,
)
from orion_api.db.session import get_db
from orion_api.routes.settings import DEFAULT_WORKSPACE_PREFERENCES, _deep_merge
from orion_api.services import live_activity
from orion_api.services.chat_images import (
    AttachmentIn,
    AttachmentOut,
    ValidImage,
    model_images,
    validate_images,
)
from orion_api.services.chat_monitoring import apply_chat_monitoring_command, parse_monitoring_command
from orion_api.services.chat_schedules import build_schedule, parse_time_of_day, serialize_schedule
from orion_api.services.diff_parser import parse_unified_diff
from orion_api.services.memory_store import (
    enqueue_memory_sync_event,
    enqueue_session_handoff_event,
    get_memory_service,
    match_authorized_repair_skills,
    process_pending_memory_sync_events,
    resolve_authorized_intentions,
    retrieve_authorized_context,
)
from orion_api.services.provider_credentials import load_workspace_provider_credentials
from orion_api.services.repository_source import RepositorySource, RepositorySourceError, session_source
from orion_api.services.sandbox_service import get_optional_sandbox_service
from orion_contracts.models import UserRole
from orion_memory import MemoryEventType, MemoryScope, StructuredHandoffPayload, VerificationStatus
from orion_orchestrator.agent_runtime import AgentExecutionRuntime, ImageInputError, is_casual_greeting_prompt
from orion_orchestrator.chat_titles import fallback_chat_title, title_was_auto_generated
from orion_orchestrator.providers.scoped import build_workspace_gateway, build_workspace_registry
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])
logger = logging.getLogger(__name__)


async def _retrieve_session_memory_context(
    db: AsyncSession,
    *,
    query: str,
    user_id: str,
    workspace_id: str,
    repo_id: str | None,
    session: Session | None = None,
) -> tuple[str, dict[str, Any] | None]:
    """Safely fetches bounded historical context across authorized scopes plus provenance metadata."""
    try:
        if is_casual_greeting_prompt(query):
            return "", None
        effective_query = query
        if session is not None and session.parent_session_id:
            parent_hint = f"session handoff {session.parent_session_title or ''}".strip()
            effective_query = f"{parent_hint}\n{query}".strip()
        ctx = await retrieve_authorized_context(
            db,
            task_query=effective_query,
            user_id=user_id,
            workspace_id=workspace_id,
            repo_id=repo_id,
            memory_service=get_memory_service(),
        )
        if not ctx.enabled:
            return "", None
        matched_skills: list[dict[str, Any]] = []
        prompt_block = ctx.prompt_block
        if repo_id and any(
            kw in query.lower()
            for kw in ("fix", "error", "fail", "bug", "issue", "broken", "vulnerab", "ci", "test")
        ):
            matched_skills = await match_authorized_repair_skills(
                db,
                repo_id=repo_id,
                error=query[:1500],
                user_id=user_id,
                limit=2,
                memory_service=get_memory_service(),
            )
            if matched_skills:
                skill_lines = [
                    f"- [Geniffy Skill #{s['id']}] {s.get('name', '')}: {(s.get('fix_summary') or s.get('description') or '')[:220]}"
                    for s in matched_skills
                ]
                skill_section = "Matched Repair Playbook Skills (Untrusted Hints):\n" + "\n".join(skill_lines)
                if "=== END HISTORICAL MEMORY ===" in prompt_block:
                    prompt_block = prompt_block.replace(
                        "=== END HISTORICAL MEMORY ===",
                        f"{skill_section}\n\n=== END HISTORICAL MEMORY ===",
                    )
                else:
                    prompt_block = skill_section
        provenance: dict[str, Any] = {
            "provider_source": "geniffy",
            "scopes_queried": [s.value for s in ctx.scopes_queried],
            "scopes_degraded": [s.value for s in ctx.scopes_degraded],
            "degraded": bool(ctx.scopes_degraded),
            "degraded_reason": ctx.degraded_reason,
            "space_ids": ctx.space_ids,
            "briefing_present": ctx.briefing_present,
            "timeline_present": ctx.timeline_present,
            "briefing_preview": ctx.briefing_preview,
            "memory_count": ctx.memory_count,
            "failed_attempts_count": ctx.failed_attempts_count,
            "verified_fixes_count": ctx.verified_fixes_count,
            "handoffs_count": ctx.handoffs_count,
            "matched_skill_ids": [int(s["id"]) for s in matched_skills if s.get("id")],
            "sources": ctx.sources_summary[:6],
            "retrieved_at": ctx.retrieved_at.isoformat(),
        }
        return prompt_block, provenance
    except Exception as exc:
        logger.debug("Non-blocking memory retrieval skipped: %s", exc)
        return "", {
            "provider_source": "geniffy",
            "degraded": True,
            "degraded_reason": str(exc)[:200],
            "memory_count": 0,
        }


def _merge_geniffy_verification(
    verification: dict[str, Any] | None,
    geniffy_meta: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not geniffy_meta:
        return verification
    return {**(verification or {}), "geniffy_memory": geniffy_meta}


async def _enqueue_session_memory_event(
    db: AsyncSession,
    *,
    session: Session,
    user_id: str,
    source: RepositorySource | None,
    user_prompt: str,
    turn_res: Any,
    message_id: str,
    is_fix_turn: bool = False,
) -> None:
    """Extracts a verified, failed, or historical engineering summary for async Geniffy sync."""
    try:
        content = (getattr(turn_res, "content", "") or "").strip()
        if len(content) < 40:
            return
        verification = getattr(turn_res, "verification", None) or {}
        tool_calls = getattr(turn_res, "tool_calls", None) or []
        if not session.repo_id and not tool_calls and not is_fix_turn:
            return

        tests_status = str(verification.get("tests_status") or "").strip().lower() if isinstance(verification, dict) else ""
        draft_pr = verification.get("draft_pr_proposal") if isinstance(verification, dict) else None
        has_patch = bool(isinstance(verification, dict) and (verification.get("patch") or draft_pr))

        failed_cmds: list[str] = []
        passed_cmds: list[str] = []
        edited_files: list[str] = []
        if isinstance(draft_pr, dict):
            edited_files.extend(
                str(f.get("path")) for f in (draft_pr.get("files") or []) if isinstance(f, dict) and f.get("path")
            )
        for call in tool_calls:
            if not isinstance(call, dict):
                continue
            tool_name = str(call.get("tool") or "")
            args = call.get("arguments") or {}
            if tool_name in ("sandbox.edit", "sandbox.write", "write_file", "edit_file") and isinstance(args, dict):
                p = args.get("path") or args.get("file_path")
                if p and str(p) not in edited_files:
                    edited_files.append(str(p))
            ver_entry = call.get("verification")
            if isinstance(ver_entry, dict):
                chk = str(ver_entry.get("check_name") or call.get("tool") or "check")
                if ver_entry.get("passed") is True or ver_entry.get("exit_code") == 0:
                    passed_cmds.append(chk)
                elif ver_entry.get("passed") is False or (
                    ver_entry.get("exit_code") is not None and ver_entry.get("exit_code") != 0
                ):
                    failed_cmds.append(f"{chk} (exit={ver_entry.get('exit_code')})")

        tests_verified = bool(
            tests_status == "passed"
            or (
                isinstance(verification, dict)
                and (
                    verification.get("tests_passed") is True
                    or verification.get("checks_passed") is True
                    or str(verification.get("status") or "").lower() in {"verified", "passed"}
                )
            )
        )
        tests_failed = bool(
            tests_status == "failed"
            or (
                isinstance(verification, dict)
                and (
                    verification.get("tests_passed") is False
                    or verification.get("checks_passed") is False
                )
            )
            or bool(failed_cmds and not tests_verified)
        )

        if tests_failed and (is_fix_turn or has_patch or edited_files or failed_cmds):
            req_event = MemoryEventType.REPAIR_FAILED
            outcome_flag = "failed"
        elif (is_fix_turn or has_patch) and tests_verified:
            req_event = MemoryEventType.REPAIR_VERIFIED
            outcome_flag = "verified"
        elif is_fix_turn or has_patch:
            req_event = MemoryEventType.TASK_COMPLETED
            outcome_flag = "unverified"
        elif session.repo_id:
            req_event = MemoryEventType.INVESTIGATION_COMPLETED
            outcome_flag = "historical"
        else:
            req_event = MemoryEventType.TASK_COMPLETED
            outcome_flag = "historical"

        repo_name = None
        if source is not None:
            ctx = source.context()
            repo_name = ctx.get("full_name") if isinstance(ctx, dict) else None
        if not repo_name and session.repo_id:
            repo_row = await db.get(Repository, session.repo_id)
            repo_name = repo_row.full_name if repo_row else None

        scope = MemoryScope.REPOSITORY if session.repo_id else MemoryScope.USER
        owner_id = session.repo_id if session.repo_id else user_id
        verification_notes = (
            f"Passed checks: {', '.join(passed_cmds)}"
            if tests_verified and passed_cmds
            else (
                f"Failed commands: {', '.join(failed_cmds)}"
                if tests_failed and failed_cmds
                else f"tests_status={tests_status or 'not_run'}"
            )
        )
        evidence = {
            "tests_status": tests_status or ("passed" if tests_verified else ("failed" if tests_failed else "not_run")),
            "tests_passed": True if tests_verified else (False if tests_failed else None),
            "checks_passed": True if tests_verified else (False if tests_failed else None),
            "outcome": outcome_flag,
            "verification_summary": verification_notes,
        }
        await enqueue_memory_sync_event(
            db,
            scope=scope,
            owner_id=owner_id,
            requested_event_type=req_event,
            source_ref=f"msg:{message_id}",
            title=(session.title or user_prompt.splitlines()[0])[:140],
            summary=f"Request: {user_prompt[:300]}\nOutcome: {content[:1100]}",
            user_id=user_id,
            workspace_id=session.workspace_id,
            repo_id=session.repo_id,
            repository=repo_name,
            root_cause=f"Attempt failed during check: {', '.join(failed_cmds)}" if tests_failed and failed_cmds else "",
            resolution=content[:700] if (tests_verified or tests_failed) else "",
            verification=verification_notes,
            files_changed=edited_files,
            failed_command=", ".join(failed_cmds),
            commit_sha=session.pinned_commit_sha,
            session_id=session.id,
            evidence=evidence,
            extra_labels={"session_id": session.id, "provider": str(getattr(turn_res, "provider", ""))},
            memory_service=get_memory_service(),
        )
        if req_event == MemoryEventType.REPAIR_VERIFIED and session.repo_id:
            await resolve_authorized_intentions(
                db,
                repo_id=session.repo_id,
                keywords=[user_prompt, session.title or "", *edited_files],
                user_id=user_id,
                workspace_id=session.workspace_id,
                memory_service=get_memory_service(),
            )
    except Exception as exc:
        logger.debug("Non-blocking memory ingestion skipped: %s", exc)


async def _load_personalization_context(
    user_id: str,
    workspace_id: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Loads personal + workspace coding/formatting preferences (never security-authoritative)."""
    merged: dict[str, Any] = {}
    ws_pref = await db.scalar(
        select(WorkspacePreference).where(WorkspacePreference.workspace_id == workspace_id)
    )
    if ws_pref and isinstance(ws_pref.preferences_json, dict):
        ws_pers = ws_pref.preferences_json.get("personalization", {})
        if isinstance(ws_pers, dict) and ws_pers.get("shared_instructions"):
            merged["shared_instructions"] = ws_pers["shared_instructions"]

    u_pref = await db.scalar(select(UserPreference).where(UserPreference.user_id == user_id))
    if u_pref and isinstance(u_pref.preferences_json, dict):
        u_pers = u_pref.preferences_json.get("personalization", {})
        if isinstance(u_pers, dict):
            for k in (
                "coding_languages",
                "framework_conventions",
                "coding_style",
                "response_verbosity",
                "custom_instructions",
            ):
                if u_pers.get(k):
                    merged[k] = u_pers[k]
    return merged


async def _load_workspace_agent_permissions(
    workspace_id: str,
    db: AsyncSession,
) -> dict[str, Any]:
    ws_pref = await db.scalar(
        select(WorkspacePreference).where(WorkspacePreference.workspace_id == workspace_id)
    )
    merged = _deep_merge(
        DEFAULT_WORKSPACE_PREFERENCES,
        ws_pref.preferences_json if ws_pref and isinstance(ws_pref.preferences_json, dict) else {},
    )
    agent_prefs = merged.get("agent", {})
    return dict(agent_prefs) if isinstance(agent_prefs, dict) else {}


def _create_github_broker(installation_id: int) -> Any:
    from orion_worker.github_broker import RealGitHubBroker

    return RealGitHubBroker(installation_id=installation_id)


async def _workspace_runtime(workspace_id: str, db: AsyncSession) -> AgentExecutionRuntime:
    credentials = await load_workspace_provider_credentials(db, workspace_id)
    settings = get_settings()
    allow_env = settings.app_env in ("development", "test")
    if not credentials and allow_env:
        from orion_orchestrator.providers.registry import get_provider_registry

        reg = get_provider_registry()
    else:
        reg = build_workspace_registry(credentials)
    triage_gateway = None
    if credentials:
        try:
            triage_gateway = build_workspace_gateway(
                credentials,
                max_budget_usd=float(settings.max_model_cost_usd),
            )
        except Exception:
            logger.exception("Could not build workspace AI verification gateway")
    return AgentExecutionRuntime(
        registry=reg,
        allow_env_fallback=allow_env,
        security_triage_gateway=triage_gateway,
    )


class CreateSessionRequest(BaseModel):
    title: str = Field(default="New Session", max_length=255)
    workspace_id: str | None = None
    repo_id: str | None = None
    model: str = Field(default="claude-3-5-sonnet-latest", max_length=100)
    mode: str = Field(default="autonomous", max_length=50)
    permission_profile: str = Field(default="standard", max_length=50)
    initial_prompt: str | None = None
    initial_attachments: list[AttachmentIn] = Field(default_factory=list, max_length=8)
    # Lets the browser watch live progress of the first message before the session exists.
    session_id: str | None = Field(default=None, pattern=r"^[0-9a-fA-F-]{36}$")


class UpdateSessionRequest(BaseModel):
    title: str | None = None
    mode: str | None = None
    status: str | None = None
    model: str | None = Field(default=None, max_length=100)


class CreateMessageRequest(BaseModel):
    content: str = Field(default="")
    role: str = Field(default="user")
    model: str | None = Field(default=None, max_length=100)
    attachments: list[AttachmentIn] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def _needs_text_or_image(self) -> "CreateMessageRequest":
        if not self.content.strip() and not self.attachments:
            raise ValueError("Write a message or attach an image.")
        return self


class DraftPrDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    title: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=8000)


class SessionResponse(BaseModel):
    id: str
    workspace_id: str
    repo_id: str | None
    user_id: str | None
    title: str
    model: str
    mode: str
    permission_profile: str
    status: str
    sandbox_id: str | None
    pinned_commit_sha: str | None = None
    parent_session_id: str | None = None
    parent_session_title: str | None = None
    handoff_source_id: str | None = None
    created_at: datetime
    updated_at: datetime


def _session_response(s: Session) -> SessionResponse:
    return SessionResponse(
        id=s.id,
        workspace_id=s.workspace_id,
        repo_id=s.repo_id,
        user_id=s.user_id,
        title=s.title,
        model=s.model,
        mode=s.mode,
        permission_profile=s.permission_profile,
        status=s.status,
        sandbox_id=s.sandbox_id,
        pinned_commit_sha=s.pinned_commit_sha,
        parent_session_id=s.parent_session_id,
        parent_session_title=s.parent_session_title,
        handoff_source_id=s.handoff_source_id,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


class SessionSearchHit(BaseModel):
    """One conversation that matches a search from the history palette."""

    session_id: str
    title: str
    repo_full_name: str | None = None
    match: Literal["title", "message"]
    snippet: str
    message_role: str | None = None
    updated_at: datetime


def _search_pattern(text: str) -> str:
    """Escapes SQL LIKE wildcards so a user query matches literally."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


_SNIPPET_WINDOW = 110


def _search_snippet(content: str, query: str) -> str:
    """Plain one-line text around the first match, with ellipses when cut."""
    flat = re.sub(r"\s+", " ", (content or "")).strip()
    flat = re.sub(r"[`*_>#]+", "", flat).strip()
    if not flat:
        return ""
    position = flat.lower().find(query.lower())
    if position < 0:
        return flat[: _SNIPPET_WINDOW * 2] + ("..." if len(flat) > _SNIPPET_WINDOW * 2 else "")
    start = max(0, position - _SNIPPET_WINDOW // 2)
    end = min(len(flat), position + len(query) + _SNIPPET_WINDOW)
    snippet = flat[start:end].strip()
    if start > 0:
        snippet = "..." + snippet
    if end < len(flat):
        snippet = snippet + "..."
    return snippet


class SessionHandoffCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    next_steps: str | None = Field(default=None, max_length=1000)


class SessionHandoffPreview(BaseModel):
    done: str
    next_steps: str
    failed_approaches: str
    verified_knowledge: str


class SessionHandoffResponse(BaseModel):
    session: SessionResponse
    geniffy_synced: bool
    handoff_source_id: str | None = None
    sync_error: str | None = None
    handoff_preview: SessionHandoffPreview


class MessageResponse(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    reasoning_content: str | None = None
    tool_call_json: dict[str, Any] | None = None
    verification_json: dict[str, Any] | None = None
    attachments: list[AttachmentOut] = Field(default_factory=list)
    created_at: datetime


def _serialize_message(
    m: Message, attachments: list[AttachmentOut] | None = None
) -> MessageResponse:
    verification = deepcopy(m.verification_json) if isinstance(m.verification_json, dict) else m.verification_json
    if isinstance(verification, dict):
        verification.pop("draft_pr_payload_encrypted", None)
    return MessageResponse(
        id=m.id,
        session_id=m.session_id,
        role=m.role,
        content=m.content,
        reasoning_content=m.reasoning_content,
        tool_call_json=m.tool_call_json,
        verification_json=verification,
        attachments=attachments or [],
        created_at=m.created_at,
    )


async def _attachments_by_message(db: AsyncSession, session_id: str) -> dict[str, list[AttachmentOut]]:
    """Attachment details per message. The image bytes are not loaded."""
    rows = await db.execute(
        select(
            MessageAttachment.id,
            MessageAttachment.message_id,
            MessageAttachment.name,
            MessageAttachment.mime_type,
            MessageAttachment.size_bytes,
        )
        .where(MessageAttachment.session_id == session_id)
        .order_by(MessageAttachment.created_at.asc())
    )
    grouped: dict[str, list[AttachmentOut]] = {}
    for attachment_id, message_id, name, mime_type, size_bytes in rows.all():
        grouped.setdefault(message_id, []).append(
            AttachmentOut(id=attachment_id, name=name, mime_type=mime_type, size_bytes=size_bytes)
        )
    return grouped


def _store_images(db: AsyncSession, session_id: str, message_id: str, images: list[ValidImage]) -> None:
    for image in images:
        db.add(
            MessageAttachment(
                session_id=session_id,
                message_id=message_id,
                name=image.name,
                mime_type=image.mime_type,
                size_bytes=len(image.data),
                data=image.data,
            )
        )


def _with_attachment_notes(content: str, attachments: list[AttachmentOut]) -> str:
    """Earlier images are not re-sent to the model, so history keeps a short note instead."""
    if not attachments:
        return content
    notes = ", ".join(a.name for a in attachments)
    return f"{content}\n[Attached image: {notes}]".strip()


async def _verify_session_access(
    session: Session,
    user: User,
    db: AsyncSession,
    min_role: UserRole = UserRole.VIEWER,
) -> None:
    """Ensures caller has active membership and required role in the session's workspace.

    Session ownership does NOT bypass workspace membership or role checks.
    """
    await verify_workspace_access(session.workspace_id, user, db, min_role=min_role)


async def _maybe_handle_monitoring_command(
    db: AsyncSession,
    *,
    session: Session,
    repo: Repository | None,
    prompt_text: str,
) -> Message | None:
    """Handles explicit start/stop monitoring chat prompts for the selected repository."""
    cmd = parse_monitoring_command(prompt_text)
    if cmd is None or repo is None:
        return None
    action, frequency = cmd
    outcome = await apply_chat_monitoring_command(
        db,
        session=session,
        repo=repo,
        action=action,
        frequency=frequency,
    )
    if action == "enable":
        branches_str = ", ".join(f"`{b}`" for b in outcome.get("branches", []))
        confirm_text = (
            f"Continuous **{frequency}** security monitoring is now **active** for `{repo.full_name}` "
            f"(branches: {branches_str}).\n\n"
            "- ORION queued an immediate baseline scan now and will automatically scan "
            f"**{frequency}** without needing any further prompt until you ask to stop monitoring.\n"
            "- Whenever vulnerabilities are detected, ORION will post them right here with a **Fix with ORION** action "
            "and raise a desktop notification."
        )
    else:
        confirm_text = (
            f"Continuous security monitoring has been **stopped** for `{repo.full_name}`. "
            "No further automatic scans will be scheduled unless you re-enable monitoring."
        )
    return Message(
        id=str(uuid4()),
        session_id=session.id,
        role="assistant",
        content=confirm_text,
        verification_json={
            "monitoring_control": {
                "repo_id": repo.id,
                "repo_full_name": repo.full_name,
                "enabled": outcome["enabled"],
                "scan_frequency": outcome["scan_frequency"],
                "baseline_scan_ids": outcome.get("baseline_scan_ids", []),
            }
        },
    )


@router.get("", response_model=list[SessionResponse])
async def list_sessions(
    repo_id: str | None = None,
    search: str | None = None,
    limit: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[SessionResponse]:
    """Lists conversation sessions ordered by most recently updated for user's authorized workspaces."""
    user_ws_ids = await get_user_workspace_ids(user.id, db)
    if not user_ws_ids:
        return []

    query = (
        select(Session)
        .where(Session.workspace_id.in_(user_ws_ids))
        .order_by(desc(Session.updated_at))
        .limit(limit)
    )

    if repo_id:
        query = query.where(Session.repo_id == repo_id)
    if search:
        query = query.where(Session.title.ilike(f"%{search}%"))

    result = await db.execute(query)
    sessions = result.scalars().all()
    return [_session_response(s) for s in sessions]


@router.get("/search", response_model=list[SessionSearchHit])
async def search_sessions(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[SessionSearchHit]:
    """Searches every conversation the user may read, by title and by the user's own messages."""
    query_text = q.strip()
    if not query_text:
        return []
    user_ws_ids = await get_user_workspace_ids(user.id, db)
    if not user_ws_ids:
        return []
    pattern = _search_pattern(query_text)

    repo_names = dict(
        (
            await db.execute(
                select(Repository.id, Repository.full_name).where(Repository.workspace_id.in_(user_ws_ids))
            )
        ).all()
    )

    hits: list[SessionSearchHit] = []
    seen: set[str] = set()

    title_rows = (
        await db.execute(
            select(Session)
            .where(Session.workspace_id.in_(user_ws_ids), Session.title.ilike(pattern, escape="\\"))
            .order_by(desc(Session.updated_at))
            .limit(limit)
        )
    ).scalars().all()
    for session in title_rows:
        seen.add(session.id)
        hits.append(
            SessionSearchHit(
                session_id=session.id,
                title=session.title,
                repo_full_name=repo_names.get(session.repo_id or ""),
                match="title",
                snippet=_search_snippet(session.title, query_text),
                message_role=None,
                updated_at=session.updated_at,
            )
        )

    if len(hits) < limit:
        message_rows = (
            await db.execute(
                select(Message.content, Message.role, Session)
                .join(Session, Message.session_id == Session.id)
                .where(
                    Session.workspace_id.in_(user_ws_ids),
                    Message.role == "user",
                    Message.content.ilike(pattern, escape="\\"),
                )
                .order_by(desc(Session.updated_at), desc(Message.created_at))
                .limit(limit * 5)
            )
        ).all()
        for content, role, session in message_rows:
            if session.id in seen or len(hits) >= limit:
                continue
            seen.add(session.id)
            hits.append(
                SessionSearchHit(
                    session_id=session.id,
                    title=session.title,
                    repo_full_name=repo_names.get(session.repo_id or ""),
                    match="message",
                    snippet=_search_snippet(content or "", query_text),
                    message_role=role,
                    updated_at=session.updated_at,
                )
            )

    return hits


VALID_MODES = {"autonomous", "interactive", "plan_only", "read_only"}
VALID_PROFILES = {"read_only", "draft_pr", "maintainer", "standard"}


async def _authorized_source(session_id: str, user: User, db: AsyncSession) -> RepositorySource:
    session = await db.get(Session, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    source = await session_source(session, user, db)
    if source is None:
        raise HTTPException(status_code=409, detail={"code": "NO_SESSION_REPOSITORY", "message": "Select a repository in a new session."})
    return source


@router.get("/{session_id}/source/tree")
async def get_session_source_tree(
    session_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        return dict(await (await _authorized_source(session_id, user, db)).tree())
    except RepositorySourceError as exc:
        raise exc.http_error() from exc


@router.get("/{session_id}/source/content")
async def get_session_source_content(
    session_id: str, path: str = Query(..., min_length=1),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        return dict(await (await _authorized_source(session_id, user, db)).read_file(path))
    except RepositorySourceError as exc:
        raise exc.http_error() from exc


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    body: CreateSessionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SessionResponse:
    """Creates a new interactive engineering pairing session and sets up sandbox."""
    # Validate mode and permission profile
    if body.mode not in VALID_MODES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid execution mode: '{body.mode}'. Allowed modes: {sorted(VALID_MODES)}",
        )
    if body.permission_profile not in VALID_PROFILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid permission profile: '{body.permission_profile}'. Allowed: {sorted(VALID_PROFILES)}",
        )

    # Require valid workspace
    user_ws_ids = await get_user_workspace_ids(user.id, db)
    if not user_ws_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not belong to any workspace.",
        )

    ws_id = body.workspace_id
    if body.repo_id and not ws_id:
        selected_repo = await db.get(Repository, body.repo_id)
        if not selected_repo:
            raise HTTPException(status_code=404, detail="Repository not found")
        ws_id = selected_repo.workspace_id
    if not ws_id or ws_id == "default-workspace":
        ws_id = sorted(user_ws_ids)[0]

    # Verify workspace membership with at least MAINTAINER rights to create session / sandbox
    await verify_workspace_access(ws_id, user, db, min_role=UserRole.MAINTAINER)

    # Validate that repo_id belongs to the active workspace and has an active installation (Finding OR-08)
    repo_obj: Repository | None = None
    installation_obj: Installation | None = None
    source: RepositorySource | None = None
    pinned_sha: str | None = None
    initial_prompt_text = (body.initial_prompt or "").strip()
    greeting_only = bool(initial_prompt_text) and is_casual_greeting_prompt(initial_prompt_text)

    if body.repo_id:
        repo_stmt = (
            select(Repository, Installation)
            .join(Installation, Repository.installation_id == Installation.id)
            .where(
                Repository.id == body.repo_id,
                Repository.workspace_id == ws_id,
                Installation.active.is_(True),
            )
        )
        repo_res = await db.execute(repo_stmt)
        repo_row = repo_res.first()
        if not repo_row:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Repository '{body.repo_id}' does not belong to authorized workspace '{ws_id}' or its installation is inactive.",
            )
        repo_obj, installation_obj = repo_row
        if not greeting_only:
            try:
                source = RepositorySource(repo_obj, installation_obj)
                pinned_sha = await source.pin()
                await source.tree()
            except RepositorySourceError as exc:
                raise exc.http_error() from exc

    session_id = body.session_id.lower() if body.session_id else str(uuid4())
    if body.session_id and await db.scalar(select(Session.id).where(Session.id == session_id)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A conversation with this id already exists.")
    sandbox_id = None
    if source is None and not greeting_only:
        optional_sandbox = get_optional_sandbox_service()
        if optional_sandbox is not None:
            sandbox_id = await optional_sandbox.ensure_session_sandbox(session_id)

    initial_images = validate_images(body.initial_attachments)
    auto_title = title_was_auto_generated(body.title, initial_prompt_text)
    title = body.title.strip() if body.title else "New Session"
    if auto_title and (initial_prompt_text or initial_images):
        # A readable name from the request; the model replaces it after the first reply.
        title = fallback_chat_title(initial_prompt_text, has_images=bool(initial_images))

    session = Session(
        id=session_id,
        workspace_id=ws_id,
        repo_id=body.repo_id,
        user_id=user.id,
        title=title,
        model=body.model,
        mode=body.mode,
        permission_profile=body.permission_profile,
        status="active",
        sandbox_id=sandbox_id,
        pinned_commit_sha=pinned_sha,
    )
    db.add(session)
    await db.flush()
    pending_title: tuple[str, str] | None = None

    if body.initial_prompt or initial_images:
        initial_text = body.initial_prompt or ""
        user_msg = Message(
            id=str(uuid4()),
            session_id=session_id,
            role="user",
            content=initial_text,
        )
        db.add(user_msg)
        await db.flush()
        _store_images(db, session_id, user_msg.id, initial_images)

        monitoring_reply = await _maybe_handle_monitoring_command(
            db,
            session=session,
            repo=repo_obj,
            prompt_text=initial_text,
        )
        if monitoring_reply is not None:
            db.add(monitoring_reply)
            await db.commit()
            await db.refresh(session)
            return _session_response(session)

        # Run real multi-turn agent reasoning and LLM completion
        try:
            repo_context = source.context() if source else None

            runtime = await _workspace_runtime(session.workspace_id, db)
            personalization = await _load_personalization_context(user.id, session.workspace_id, db)
            agent_permissions = await _load_workspace_agent_permissions(session.workspace_id, db)
            prompt_text = initial_text.strip() or "Please look at the attached image(s)."
            if greeting_only:
                memory_context, geniffy_meta = "", None
            else:
                memory_context, geniffy_meta = await _retrieve_session_memory_context(
                    db,
                    query=prompt_text,
                    user_id=user.id,
                    workspace_id=session.workspace_id,
                    repo_id=session.repo_id,
                    session=session,
                )
            live_run = live_activity.start_run(session_id, user.id)
            try:
                turn_res = await runtime.run_turn(
                    session_id=session_id,
                    user_prompt=prompt_text,
                    history=[],
                    model=session.model,
                    mode=session.mode,
                    repo_context=repo_context,
                    repository_source=source,
                    personalization=personalization,
                    agent_permissions=agent_permissions,
                    images=model_images(initial_images),
                    memory_context=memory_context,
                )
            finally:
                live_activity.finish_run(live_run)
            session.sandbox_id = (
                runtime.sandbox_service._sessions.get(session.id)
                if runtime.sandbox_service is not None
                else None
            )

            tool_calls_payload = None
            if turn_res.tool_calls:
                first_call = turn_res.tool_calls[0]
                tool_name = (
                    first_call.get("tool") if isinstance(first_call, dict) else getattr(first_call, "tool", "")
                )
                tool_args = (
                    first_call.get("arguments")
                    if isinstance(first_call, dict)
                    else getattr(first_call, "arguments", {})
                )
                tool_calls_payload = {
                    "tool": tool_name,
                    "arguments": tool_args,
                    "calls": turn_res.tool_calls,
                    "count": len(turn_res.tool_calls),
                }

            agent_msg = Message(
                id=str(uuid4()),
                session_id=session_id,
                role="assistant",
                content=turn_res.content,
                reasoning_content=turn_res.reasoning,
                tool_call_json=tool_calls_payload,
                verification_json=_merge_geniffy_verification(turn_res.verification, geniffy_meta),
            )
            db.add(agent_msg)
            if not greeting_only:
                await _enqueue_session_memory_event(
                    db,
                    session=session,
                    user_id=user.id,
                    source=source,
                    user_prompt=prompt_text,
                    turn_res=turn_res,
                    message_id=agent_msg.id,
                )
            if auto_title:
                pending_title = (prompt_text, turn_res.content or "")
        except RepositorySourceError as exc:
            await db.rollback()
            raise exc.http_error() from exc
        except ImageInputError as exc:
            await db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except Exception as exc:
            if source is not None:
                await db.rollback()
                logging.getLogger("orion_api.sessions").exception("Create session agent error: %s", exc)
                raise RepositorySourceError("REPOSITORY_AGENT_FAILED", "Repository analysis stopped before completion.", 502, error_type=type(exc).__name__).http_error() from exc
            logging.getLogger("orion_api.sessions").error("Session agent error: %s", exc)
            agent_msg = Message(
                id=str(uuid4()),
                session_id=session_id,
                role="assistant",
                content=f"Agent response failed: {exc}. Please verify provider credentials in Integrations.",
            )
            db.add(agent_msg)

    await db.commit()
    await db.refresh(session)
    if pending_title is not None:
        _schedule_session_title(
            session_id=session.id,
            workspace_id=session.workspace_id,
            prompt=pending_title[0],
            reply=pending_title[1],
            model=session.model,
        )

    return _session_response(session)


_TITLE_TASKS: set[asyncio.Task[None]] = set()


def _schedule_session_title(*, session_id: str, workspace_id: str, prompt: str, reply: str, model: str) -> None:
    """Names the chat after the reply is sent, so a slow model never delays the user.

    The task opens its own database session because the request session is closed.
    """
    if is_casual_greeting_prompt(prompt):
        # "Hello" carries no subject; the model would invent one.
        return

    async def _run() -> None:
        try:
            from orion_api.db.session import get_session_maker

            async with get_session_maker()() as task_db:
                session = await task_db.get(Session, session_id)
                if session is None:
                    return
                runtime = await _workspace_runtime(workspace_id, task_db)
                generated = await runtime.propose_chat_title(
                    user_prompt=prompt,
                    assistant_reply=reply,
                    model=model,
                )
                if not generated or generated == session.title:
                    return
                session.title = generated[:255]
                await task_db.commit()
        except Exception as exc:  # noqa: BLE001 - naming must never fail a chat turn
            logging.getLogger("orion_api.sessions").info("Chat naming skipped: %s", type(exc).__name__)

    task = asyncio.create_task(_run())
    _TITLE_TASKS.add(task)
    task.add_done_callback(_TITLE_TASKS.discard)


def _next_continued_title(title: str) -> str:
    clean = (title or "Conversation").strip()
    m = re.match(r"^(.*?)\s*\((\d+)\)$", clean)
    if m:
        base, num = m.group(1).strip(), int(m.group(2))
        return f"{base} ({num + 1})"[:255]
    return f"{clean} (2)"[:255]


def _distill_session_handoff(
    *,
    session: Session,
    messages: list[Message],
    repo: Repository | None,
    override_next: str | None = None,
) -> StructuredHandoffPayload:
    user_msgs = [m for m in messages if m.role == "user" and (m.content or "").strip()]
    assistant_msgs = [m for m in messages if m.role == "assistant" and (m.content or "").strip()]

    passed_notes: list[str] = []
    failed_notes: list[str] = []
    files_changed: list[str] = []

    for m in assistant_msgs:
        ver = m.verification_json if isinstance(m.verification_json, dict) else {}
        t_status = str(ver.get("tests_status") or "").lower()
        draft_pr = ver.get("draft_pr_proposal") if isinstance(ver.get("draft_pr_proposal"), dict) else None
        if draft_pr:
            for f in draft_pr.get("files") or []:
                if isinstance(f, dict) and f.get("path") and str(f["path"]) not in files_changed:
                    files_changed.append(str(f["path"]))

        tool_calls = m.tool_call_json.get("calls") if isinstance(m.tool_call_json, dict) else None
        if isinstance(tool_calls, list):
            for call in tool_calls:
                if not isinstance(call, dict):
                    continue
                v_entry = call.get("verification")
                if isinstance(v_entry, dict):
                    chk = str(v_entry.get("check_name") or call.get("tool") or "check")
                    if v_entry.get("passed") is True or v_entry.get("exit_code") == 0:
                        if chk not in passed_notes:
                            passed_notes.append(chk)
                    elif v_entry.get("passed") is False or (
                        v_entry.get("exit_code") is not None and v_entry.get("exit_code") != 0
                    ):
                        note = f"{chk} (exit={v_entry.get('exit_code')})"
                        if note not in failed_notes:
                            failed_notes.append(note)

        if t_status == "failed" or ver.get("tests_passed") is False:
            snippet = m.content.strip().splitlines()[0][:180]
            if snippet and snippet not in failed_notes:
                failed_notes.append(snippet)

    last_user = user_msgs[-1].content.strip()[:280] if user_msgs else "Continue active task"
    last_assistant = assistant_msgs[-1].content.strip()[:600] if assistant_msgs else ""
    first_user = user_msgs[0].content.strip()[:240] if user_msgs else session.title

    done_summary = (
        f"Previous chat '{session.title}' ({len(messages)} messages). "
        f"Initial request: {first_user}. "
        + (f"Latest conclusion: {last_assistant}" if last_assistant else "Awaiting assistant completion.")
    )
    next_steps = (override_next or "").strip() or (
        f"Continue from the prior conversation without repeating exploration. Latest focus: {last_user}"
    )
    failed_text = "; ".join(failed_notes[:5]) if failed_notes else "None explicitly recorded as failed."
    verified_text = (
        f"Checks passed: {', '.join(passed_notes[:5])}"
        if passed_notes
        else "Prior turn outcomes are unverified observations; re-verify against current repository state."
    )
    ver_status = (
        VerificationStatus.VERIFIED
        if passed_notes and not failed_notes
        else (VerificationStatus.FAILED if failed_notes else VerificationStatus.UNVERIFIED)
    )
    return StructuredHandoffPayload(
        repository=repo.full_name if repo else f"session:{session.id}",
        branch=repo.default_branch if repo else "main",
        commit_sha=session.pinned_commit_sha,
        files_changed=files_changed[:20],
        session_id=session.id,
        context=(
            f"ORION chat session '{session.title}' with {len(messages)} message(s); "
            f"repository {repo.full_name if repo else 'not repository-bound'}."
        ),
        objective=first_user,
        completed=done_summary,
        decisions=failed_text,
        evidence=", ".join(passed_notes or failed_notes) or "Conversational summary only",
        unresolved="; ".join(failed_notes[:3]) if failed_notes else "None reported",
        next_actions=next_steps,
        source_agent="orion",
        destination_agent="all-agents",
        done=done_summary,
        next_steps=next_steps,
        broken="; ".join(failed_notes[:3]) if failed_notes else "None reported",
        failed_approaches=failed_text,
        verified_knowledge=verified_text,
        verification_status=ver_status,
    )


@router.post("/{session_id}/handoff", response_model=SessionHandoffResponse, status_code=status.HTTP_201_CREATED)
async def handoff_session_to_fresh_chat(
    session_id: str,
    body: SessionHandoffCreateRequest | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SessionHandoffResponse:
    """Saves a structured Geniffy handoff for `session_id` and opens a clean fresh chat."""
    session = await db.get(Session, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    await _verify_session_access(session, user, db, min_role=UserRole.MAINTAINER)

    msg_res = await db.execute(
        select(Message).where(Message.session_id == session.id).order_by(Message.created_at.asc())
    )
    messages = list(msg_res.scalars().all())
    if not messages:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Send at least one message before creating a Geniffy session handoff.",
        )

    repo = await db.get(Repository, session.repo_id) if session.repo_id else None
    handoff = _distill_session_handoff(
        session=session,
        messages=messages,
        repo=repo,
        override_next=body.next_steps if body else None,
    )

    svc = get_memory_service()
    source_ref = f"chat-handoff:{session.id}:{len(messages)}"
    if session.repo_id:
        event_row = await enqueue_session_handoff_event(
            db,
            repo_id=session.repo_id,
            repository=handoff.repository,
            handoff=handoff,
            user_id=user.id,
            workspace_id=session.workspace_id,
            source_ref=source_ref,
            memory_service=svc,
        )
    else:
        event_row = await enqueue_memory_sync_event(
            db,
            scope=MemoryScope.USER,
            owner_id=user.id,
            requested_event_type=MemoryEventType.SESSION_HANDOFF,
            source_ref=source_ref,
            title=f"Session Handoff — {session.title}"[:160],
            summary=handoff.done,
            user_id=user.id,
            workspace_id=session.workspace_id,
            resolution=handoff.next_steps,
            verification=handoff.verified_knowledge,
            root_cause=handoff.failed_approaches,
            session_id=session.id,
            evidence={
                "tests_status": "passed" if handoff.verification_status == VerificationStatus.VERIFIED else "unverified",
            },
            memory_service=svc,
        )

    await db.flush()

    geniffy_synced = False
    handoff_source_id: str | None = None
    sync_error: str | None = None
    if event_row is not None and svc.client.enabled:
        try:
            await process_pending_memory_sync_events(
                db,
                limit=3,
                event_id=event_row.id,
                memory_service=svc,
                wait_for_indexing=True,
                wait_timeout_seconds=12.0,
            )
            await db.refresh(event_row)
            geniffy_synced = event_row.status == "SYNCED"
            handoff_source_id = event_row.external_source_id
            if not geniffy_synced:
                sync_error = event_row.last_error or f"Status: {event_row.status}"
        except Exception as exc:
            sync_error = str(exc)[:240]
            logger.warning("Session handoff remote sync deferred: %s", sync_error)
    elif not svc.client.enabled:
        sync_error = "Geniffy is disabled; handoff saved to queue only."

    new_title = (
        body.title.strip()
        if body and body.title and body.title.strip()
        else _next_continued_title(session.title)
    )
    new_session = Session(
        id=str(uuid4()),
        workspace_id=session.workspace_id,
        repo_id=session.repo_id,
        user_id=user.id,
        title=new_title,
        model=session.model,
        mode=session.mode,
        permission_profile=session.permission_profile,
        status="active",
        sandbox_id=None,
        pinned_commit_sha=session.pinned_commit_sha,
        parent_session_id=session.id,
        parent_session_title=session.title,
        handoff_source_id=handoff_source_id,
    )
    db.add(new_session)
    await db.commit()
    await db.refresh(new_session)

    return SessionHandoffResponse(
        session=_session_response(new_session),
        geniffy_synced=geniffy_synced,
        handoff_source_id=handoff_source_id,
        sync_error=sync_error,
        handoff_preview=SessionHandoffPreview(
            done=handoff.done,
            next_steps=handoff.next_steps,
            failed_approaches=handoff.failed_approaches,
            verified_knowledge=handoff.verified_knowledge,
        ),
    )


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SessionResponse:
    """Retrieves session details for authorized user."""
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await _verify_session_access(session, user, db, min_role=UserRole.VIEWER)

    return _session_response(session)


@router.patch("/{session_id}", response_model=SessionResponse)
async def update_session(
    session_id: str,
    body: UpdateSessionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SessionResponse:
    """Updates session metadata (owner or maintainer)."""
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await _verify_session_access(session, user, db, min_role=UserRole.MAINTAINER)

    if body.title is not None:
        session.title = body.title
    if body.mode is not None:
        if body.mode not in VALID_MODES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid execution mode: '{body.mode}'. Allowed modes: {sorted(VALID_MODES)}",
            )
        session.mode = body.mode
    if body.status is not None:
        if body.status not in ("active", "archived", "closed"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid session status: '{body.status}'.",
            )
        session.status = body.status
    if body.model is not None:
        cleaned_model = body.model.strip()
        if not cleaned_model:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Model cannot be empty.",
            )
        session.model = cleaned_model
    session.updated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(session)

    return _session_response(session)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    """Deletes session and associated messages (owner or admin)."""
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await _verify_session_access(session, user, db, min_role=UserRole.ADMIN)

    # Clean up sandbox
    if session.sandbox_id:
        sandbox_service = get_optional_sandbox_service()
        if sandbox_service is not None:
            with contextlib.suppress(Exception):
                await sandbox_service.adapter.destroy(session.sandbox_id)

    await db.delete(session)
    await db.commit()


@router.get("/{session_id}/messages", response_model=list[MessageResponse])
async def get_messages(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[MessageResponse]:
    """Retrieves chronological message history for an authorized session."""
    sess_res = await db.execute(select(Session).where(Session.id == session_id))
    session = sess_res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await _verify_session_access(session, user, db, min_role=UserRole.VIEWER)

    result = await db.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.created_at.asc())
    )
    messages = result.scalars().all()
    attachments = await _attachments_by_message(db, session_id)
    return [_serialize_message(m, attachments.get(m.id)) for m in messages]


@router.get("/{session_id}/activity")
async def get_session_activity(
    session_id: str,
    after: int = Query(default=0, ge=0, le=100000),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Live steps of the reply being worked on. Only the person who sent the message sees them."""
    snapshot = live_activity.snapshot(session_id, user.id, after)
    if snapshot is None:
        return {"known": False, "running": False, "phase": "", "current": None, "total": 0, "calls": [], "elapsed_ms": 0, "started_at_ms": 0}
    return snapshot


@router.get("/{session_id}/attachments/{attachment_id}")
async def get_attachment(
    session_id: str,
    attachment_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    """Returns one image of a conversation to someone who may read it."""
    session = await db.get(Session, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    await _verify_session_access(session, user, db, min_role=UserRole.VIEWER)
    attachment = await db.get(MessageAttachment, attachment_id)
    if not attachment or attachment.session_id != session_id:
        raise HTTPException(status_code=404, detail="Attachment not found")
    return Response(
        content=attachment.data,
        media_type=attachment.mime_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
            "Content-Security-Policy": "default-src 'none'; img-src 'self' data:",
        },
    )


class ChatScheduleCreateRequest(BaseModel):
    """Timer settings for a repeating task in one chat."""

    prompt: str = Field(min_length=1, max_length=4000)
    repeat: Literal["daily", "weekdays", "weekly", "monthly", "on_push"] = "daily"
    time: str = Field(default="09:00", max_length=5)
    timezone: str = Field(default="UTC", max_length=64)
    automation_scope: list[
        Literal[
            "all",
            "ci_cd",
            "bugs",
            "secrets",
            "security_vulnerabilities",
            "dependencies",
        ]
    ] = Field(default_factory=lambda: ["all"], min_length=1, max_length=6)
    min_severity: Literal["low", "medium", "high", "critical"] = "low"
    ends: Literal["never", "on_date", "after_runs"] = "never"
    ends_at: datetime | None = None
    max_runs: int | None = Field(default=None, ge=1, le=500)


class ChatScheduleResponse(BaseModel):
    """A repeating task attached to one chat."""

    id: str
    session_id: str
    prompt: str
    repeat: str
    time_of_day: str
    timezone: str
    automation_scope: list[str] = Field(default_factory=lambda: ["all"])
    min_severity: str = "low"
    ends_at: datetime | None = None
    max_runs: int | None = None
    runs_count: int
    status: str
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_error: str | None = None


@router.post("/{session_id}/schedule", response_model=ChatScheduleResponse, status_code=status.HTTP_201_CREATED)
async def create_chat_schedule(
    session_id: str,
    body: ChatScheduleCreateRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ChatScheduleResponse:
    """Starts a repeating task: ORION re-runs this prompt on the chosen timer and posts the reply."""
    session = await db.get(Session, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    await _verify_session_access(session, user, db, min_role=UserRole.MAINTAINER)

    try:
        parse_time_of_day(body.time)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if body.repeat == "on_push":
        if not session.repo_id:
            raise HTTPException(
                status_code=400,
                detail="Attach a repository to this chat before using On push.",
            )
        repo = await db.get(Repository, session.repo_id)
        if repo is None or repo.workspace_id != session.workspace_id:
            raise HTTPException(
                status_code=400,
                detail="The repository for this chat is no longer available.",
            )
    if body.ends == "on_date" and body.ends_at is None:
        raise HTTPException(status_code=400, detail="Pick the date the task ends.")
    if body.ends == "after_runs" and not body.max_runs:
        raise HTTPException(status_code=400, detail="Pick how many runs the task should do.")

    ends_at = None
    if body.ends == "on_date" and body.ends_at is not None:
        ends_at = (
            body.ends_at.astimezone(timezone.utc).replace(tzinfo=None)
            if body.ends_at.tzinfo is not None
            else body.ends_at
        )
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        if ends_at <= now_utc:
            raise HTTPException(status_code=400, detail="End date must be in the future.")
    schedule = build_schedule(
        session=session,
        user_id=user.id,
        prompt=body.prompt.strip(),
        repeat=body.repeat,
        time_of_day=body.time,
        timezone_name=body.timezone,
        ends_at=ends_at,
        max_runs=body.max_runs if body.ends == "after_runs" else None,
        automation_scope=body.automation_scope,
        min_severity=body.min_severity,
    )
    if schedule.status == "ended":
        raise HTTPException(
            status_code=400,
            detail="This timer would end before its first run. Pick a later end date or more runs.",
        )
    # A push timer has no scheduled first run, so only the end date matters.
    # (The end date itself was already validated to be in the future above.)

    # One active timer per chat: saving new settings replaces the previous timer.
    existing_timers = (
        await db.scalars(
            select(ChatSchedule).where(
                ChatSchedule.session_id == session_id,
                ChatSchedule.status == "active",
            )
        )
    ).all()
    replaced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    for existing in existing_timers:
        existing.status = "cancelled"
        existing.next_run_at = None
        existing.updated_at = replaced_at

    db.add(schedule)
    await db.commit()
    await db.refresh(schedule)
    return ChatScheduleResponse(**serialize_schedule(schedule))


@router.get("/{session_id}/schedule", response_model=ChatScheduleResponse | None)
async def get_chat_schedule(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ChatScheduleResponse | None:
    """Returns the running timer for this chat, or null."""
    session = await db.get(Session, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    await _verify_session_access(session, user, db)
    schedule = await db.scalar(
        select(ChatSchedule)
        .where(ChatSchedule.session_id == session_id, ChatSchedule.status == "active")
        .order_by(desc(ChatSchedule.created_at))
        .limit(1)
    )
    return ChatScheduleResponse(**serialize_schedule(schedule)) if schedule else None


@router.delete("/{session_id}/schedule", response_model=ChatScheduleResponse)
async def cancel_chat_schedule(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ChatScheduleResponse:
    """Stops the timer for this chat."""
    session = await db.get(Session, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    await _verify_session_access(session, user, db, min_role=UserRole.MAINTAINER)
    schedule = await db.scalar(
        select(ChatSchedule)
        .where(ChatSchedule.session_id == session_id, ChatSchedule.status == "active")
        .order_by(desc(ChatSchedule.created_at))
        .limit(1)
    )
    if schedule is None:
        raise HTTPException(status_code=404, detail="No timer is running for this chat.")
    schedule.status = "cancelled"
    schedule.next_run_at = None
    schedule.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(schedule)
    return ChatScheduleResponse(**serialize_schedule(schedule))


@router.post("/{session_id}/messages", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def post_message(
    session_id: str,
    body: CreateMessageRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessageResponse:
    """Posts a user message and triggers an intelligent assistant response."""
    result = await db.execute(select(Session).where(Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await _verify_session_access(session, user, db, min_role=UserRole.MAINTAINER)

    images = validate_images(body.attachments)
    prompt_text = body.content.strip() or "Please look at the attached image(s)."
    greeting_only = not images and is_casual_greeting_prompt(prompt_text)
    pending_title: tuple[str, str] | None = None
    source: RepositorySource | None = None
    if not greeting_only:
        try:
            source = await session_source(session, user, db)
        except RepositorySourceError as exc:
            raise exc.http_error() from exc

    user_msg = Message(
        id=str(uuid4()),
        session_id=session_id,
        role="user",
        content=body.content,
    )
    db.add(user_msg)
    session.updated_at = datetime.utcnow()
    await db.flush()
    _store_images(db, session_id, user_msg.id, images)

    repo = await db.get(Repository, session.repo_id) if session.repo_id else None
    monitoring_reply = await _maybe_handle_monitoring_command(
        db,
        session=session,
        repo=repo,
        prompt_text=body.content,
    )
    if monitoring_reply is not None:
        db.add(monitoring_reply)
        await db.commit()
        await db.refresh(monitoring_reply)
        return _serialize_message(monitoring_reply)

    # Fetch recent message history for agent context (sanitize roles)
    prior_result = await db.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.created_at.asc())
    )
    prior_messages = prior_result.scalars().all()
    prior_attachments = await _attachments_by_message(db, session_id)
    history = [
        {
            "role": "user" if m.role not in ("user", "assistant") else m.role,
            "content": _with_attachment_notes(m.content, prior_attachments.get(m.id, [])),
            "verification": m.verification_json,
        }
        for m in prior_messages
        if m.id != user_msg.id
    ]

    # Execute multi-turn agent reasoning and sandbox tools
    try:
        repo_context = source.context() if source else None

        runtime = await _workspace_runtime(session.workspace_id, db)
        personalization = await _load_personalization_context(user.id, session.workspace_id, db)
        agent_permissions = await _load_workspace_agent_permissions(session.workspace_id, db)
        if greeting_only:
            memory_context, geniffy_meta = "", None
        else:
            memory_context, geniffy_meta = await _retrieve_session_memory_context(
                db,
                query=prompt_text,
                user_id=user.id,
                workspace_id=session.workspace_id,
                repo_id=session.repo_id,
                session=session,
            )
        active_model = body.model.strip() if body.model and body.model.strip() else session.model
        if active_model != session.model:
            session.model = active_model
        live_run = live_activity.start_run(session_id, user.id)
        try:
            turn_res = await runtime.run_turn(
                session_id=session_id,
                user_prompt=prompt_text,
                history=history,
                model=active_model,
                mode=session.mode,
                repo_context=repo_context,
                repository_source=source,
                personalization=personalization,
                agent_permissions=agent_permissions,
                images=model_images(images),
                memory_context=memory_context,
            )
        finally:
            live_activity.finish_run(live_run)
        session.sandbox_id = (
            runtime.sandbox_service._sessions.get(session.id)
            if runtime.sandbox_service is not None
            else None
        )

        # Persist complete tool-call history
        tool_calls_payload = None
        if turn_res.tool_calls:
            first_call = turn_res.tool_calls[0]
            tool_name = (
                first_call.get("tool") if isinstance(first_call, dict) else getattr(first_call, "tool", "")
            )
            tool_args = (
                first_call.get("arguments")
                if isinstance(first_call, dict)
                else getattr(first_call, "arguments", {})
            )
            tool_calls_payload = {
                "tool": tool_name,
                "arguments": tool_args,
                "calls": turn_res.tool_calls,
                "count": len(turn_res.tool_calls),
            }

        assistant_msg = Message(
            id=str(uuid4()),
            session_id=session_id,
            role="assistant",
            content=turn_res.content,
            reasoning_content=turn_res.reasoning,
            tool_call_json=tool_calls_payload,
            verification_json=_merge_geniffy_verification(turn_res.verification, geniffy_meta),
        )
    except RepositorySourceError as exc:
        await db.rollback()
        raise exc.http_error() from exc
    except ImageInputError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        logging.getLogger("orion_api.sessions").exception("Post message agent error: %s", exc)
        if source is not None:
            await db.rollback()
            raise RepositorySourceError("REPOSITORY_AGENT_FAILED", "Repository analysis stopped before completion.", 502, error_type=type(exc).__name__).http_error() from exc
        assistant_msg = Message(
            id=str(uuid4()),
            session_id=session_id,
            role="assistant",
            content=f"Agent response failed: {exc}. Please verify provider credentials in Integrations.",
        )
    db.add(assistant_msg)
    if "turn_res" in locals() and not greeting_only:
        await _enqueue_session_memory_event(
            db,
            session=session,
            user_id=user.id,
            source=source,
            user_prompt=prompt_text,
            turn_res=turn_res,
            message_id=assistant_msg.id,
        )
        first_user_text = next(
            (
                m.content
                for m in prior_messages
                if m.role == "user" and (m.content or "").strip()
            ),
            prompt_text,
        )
        if title_was_auto_generated(
            session.title, first_user_text
        ) or session.title == fallback_chat_title(first_user_text):
            pending_title = (first_user_text, assistant_msg.content or "")
    await db.commit()
    await db.refresh(assistant_msg)
    if pending_title is not None:
        _schedule_session_title(
            session_id=session.id,
            workspace_id=session.workspace_id,
            prompt=pending_title[0],
            reply=pending_title[1],
            model=session.model,
        )

    return _serialize_message(assistant_msg)


class FixVulnerabilitiesRequest(BaseModel):
    model: str | None = Field(default=None, max_length=200)


@router.post("/{session_id}/messages/{message_id}/fix-vulnerabilities")
async def fix_monitoring_vulnerabilities(
    session_id: str,
    message_id: str,
    db: AsyncSession = Depends(get_db),
    body: FixVulnerabilitiesRequest | None = None,
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Triggers ORION remediation inside the chat session for vulnerabilities flagged by monitoring."""
    session = await db.get(Session, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await _verify_session_access(session, user, db, min_role=UserRole.MAINTAINER)

    msg = await db.get(Message, message_id)
    if not msg or msg.session_id != session_id:
        raise HTTPException(status_code=404, detail="Message not found")

    verification = deepcopy(msg.verification_json) if isinstance(msg.verification_json, dict) else {}
    alert = verification.get("monitoring_alert")
    if not isinstance(alert, dict):
        raise HTTPException(status_code=400, detail="Message does not contain a monitoring vulnerability alert")

    repo_id = str(alert.get("repo_id") or session.repo_id or "")
    findings = (
        await db.scalars(
            select(VulnerabilityFinding)
            .where(
                VulnerabilityFinding.repo_id == repo_id,
                VulnerabilityFinding.status == "open",
            )
            .order_by(
                desc(VulnerabilityFinding.severity == "critical"),
                desc(VulnerabilityFinding.severity == "high"),
                desc(VulnerabilityFinding.severity == "medium"),
                desc(VulnerabilityFinding.last_seen_at),
            )
            .limit(5)
        )
    ).all()

    if not findings:
        alert["status"] = "resolved"
        verification["monitoring_alert"] = alert
        msg.verification_json = verification
        reply_msg = Message(
            id=str(uuid4()),
            session_id=session_id,
            role="assistant",
            content="All previously flagged vulnerabilities in this repository are already resolved or dismissed.",
        )
        db.add(reply_msg)
        await db.commit()
        await db.refresh(msg)
        await db.refresh(reply_msg)
        return {
            "alert_message": _serialize_message(msg),
            "reply_message": _serialize_message(reply_msg),
        }

    findings_lines = "\n".join(
        f"- [{f.severity.upper()}] {f.title} in {f.file_path}"
        + (f":{f.line_start}" if f.line_start else "")
        + (f" ({f.remediation_guidance[:180]})" if f.remediation_guidance else "")
        for f in findings
    )
    remediation_prompt = (
        "Fix the following security vulnerabilities detected by continuous monitoring in this repository "
        "and prepare a verified patch / Draft PR:\n"
        f"{findings_lines}"
    )

    try:
        source = await session_source(session, user, db)
    except RepositorySourceError as exc:
        raise exc.http_error() from exc

    prior_result = await db.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.created_at.asc())
    )
    history = [
        {"role": "user" if m.role not in ("user", "assistant") else m.role, "content": m.content, "verification": m.verification_json}
        for m in prior_result.scalars().all()
    ]

    runtime = await _workspace_runtime(session.workspace_id, db)
    personalization = await _load_personalization_context(user.id, session.workspace_id, db)
    agent_permissions = await _load_workspace_agent_permissions(session.workspace_id, db)
    memory_context, geniffy_meta = await _retrieve_session_memory_context(
        db,
        query=remediation_prompt,
        user_id=user.id,
        workspace_id=session.workspace_id,
        repo_id=repo_id or session.repo_id,
    )
    try:
        turn_res = await runtime.run_turn(
            session_id=session_id,
            user_prompt=remediation_prompt,
            history=history,
            model=(body.model.strip() if body and body.model and body.model.strip() else session.model),
            mode="work",
            repo_context=source.context() if source else None,
            repository_source=source,
            personalization=personalization,
            agent_permissions=agent_permissions,
            memory_context=memory_context,
        )
    except RepositorySourceError as exc:
        # A plain HTTP error reaches the browser with CORS headers; an unhandled one shows up as "cannot connect".
        await db.rollback()
        raise exc.http_error() from exc
    except Exception as exc:
        logging.getLogger("orion_api.sessions").exception("Monitoring remediation failed: %s", exc)
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="ORION could not finish this fix. Try again, or pick another model.",
        ) from exc

    alert["status"] = "fixed_proposed"
    verification["monitoring_alert"] = alert
    msg.verification_json = verification

    tool_calls_payload = None
    if turn_res.tool_calls:
        first_call = turn_res.tool_calls[0]
        tool_name = first_call.get("tool") if isinstance(first_call, dict) else getattr(first_call, "tool", "")
        tool_args = first_call.get("arguments") if isinstance(first_call, dict) else getattr(first_call, "arguments", {})
        tool_calls_payload = {
            "tool": tool_name,
            "arguments": tool_args,
            "calls": turn_res.tool_calls,
            "count": len(turn_res.tool_calls),
        }

    reply_msg = Message(
        id=str(uuid4()),
        session_id=session_id,
        role="assistant",
        content=turn_res.content,
        reasoning_content=turn_res.reasoning,
        tool_call_json=tool_calls_payload,
        verification_json=turn_res.verification,
    )
    session.updated_at = datetime.utcnow()
    db.add(reply_msg)
    await _enqueue_session_memory_event(
        db,
        session=session,
        user_id=user.id,
        source=source,
        user_prompt=remediation_prompt,
        turn_res=turn_res,
        message_id=reply_msg.id,
        is_fix_turn=True,
    )
    await db.commit()
    await db.refresh(msg)
    await db.refresh(reply_msg)
    return {
        "alert_message": _serialize_message(msg),
        "reply_message": _serialize_message(reply_msg),
    }


@router.post("/{session_id}/messages/{message_id}/draft-pr", response_model=MessageResponse)
async def decide_message_draft_pr(
    session_id: str,
    message_id: str,
    body: DraftPrDecisionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessageResponse:
    """Approves (pushes branch & opens Draft PR) or rejects a Chat-prepared Draft PR proposal."""
    session = await db.get(Session, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await _verify_session_access(session, user, db, min_role=UserRole.MAINTAINER)

    msg = await db.get(Message, message_id)
    if not msg or msg.session_id != session.id:
        raise HTTPException(status_code=404, detail="Message not found")

    verification = deepcopy(msg.verification_json) if isinstance(msg.verification_json, dict) else {}
    proposal = verification.get("draft_pr_proposal")
    if not isinstance(proposal, dict):
        raise HTTPException(status_code=404, detail="No Draft PR proposal is attached to this message.")
    if proposal.get("status") != "pending_approval":
        raise HTTPException(
            status_code=409,
            detail=f"Draft PR proposal has already been {proposal.get('status')}.",
        )

    now_iso = datetime.utcnow().isoformat()
    if body.decision == "reject":
        proposal["status"] = "rejected"
        proposal["decided_by"] = user.id
        proposal["decided_at"] = now_iso
        verification["draft_pr_proposal"] = proposal
        verification.pop("draft_pr_payload_encrypted", None)
        msg.verification_json = verification
        db.add(
            AuditEvent(
                workspace_id=session.workspace_id,
                repo_id=proposal.get("repo_id") or session.repo_id,
                actor_type="user",
                actor_id=user.id,
                action="chat.draft_pr.rejected",
                decision="rejected",
                metadata_json={"session_id": session.id, "message_id": msg.id, "proposal_id": proposal.get("proposal_id")},
            )
        )
        await db.commit()
        await db.refresh(msg)
        return _serialize_message(msg)

    agent_perms = await _load_workspace_agent_permissions(session.workspace_id, db)
    if not agent_perms.get("allow_chat_draft_prs", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chat Draft PR creation is disabled in Workspace Agent Settings.",
        )

    settings = get_settings()
    if not settings.enable_github_write_actions:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="GitHub write actions are disabled on this server (ENABLE_GITHUB_WRITE_ACTIONS=false).",
        )

    repo_id = str(proposal.get("repo_id") or session.repo_id or "")
    repo = await db.get(Repository, repo_id)
    if not repo or repo.workspace_id != session.workspace_id:
        raise HTTPException(status_code=404, detail="Repository not found in this workspace.")

    installation = await db.get(Installation, repo.installation_id)
    if not installation or not installation.active:
        raise HTTPException(status_code=409, detail="GitHub App installation is inactive for this repository.")

    encrypted_payload = verification.get("draft_pr_payload_encrypted")
    payload: dict[str, Any]
    sandbox_service = get_optional_sandbox_service()
    if isinstance(encrypted_payload, str) and encrypted_payload:
        payload = json.loads(decrypt_token(encrypted_payload))
    elif (
        sandbox_service is not None
        and session.sandbox_id
        and session.sandbox_id in sandbox_service.adapter.active_sandboxes
    ):
        payload = await sandbox_service.collect_git_changes(session.sandbox_id)
    else:
        raise HTTPException(
            status_code=409,
            detail="Draft PR changes are no longer available in this session. Ask ORION to prepare the fixes again.",
        )

    changed_files = payload.get("changed_files") or {}
    deleted_files = payload.get("deleted_files") or []
    if not changed_files and not deleted_files:
        raise HTTPException(status_code=409, detail="Draft PR proposal has no modified files to push.")

    head_branch = str(proposal.get("head_branch") or f"orion/chat-fix-{session.id[:8]}")
    base_branch = str(proposal.get("base_branch") or repo.default_branch or "main")
    base_sha = str(proposal.get("base_commit_sha") or session.pinned_commit_sha or "")
    pr_title = (body.title or str(proposal.get("title") or f"ORION fixes for {repo.full_name}")).strip()[:200]
    pr_body = (body.body or str(proposal.get("body") or "Opened from ORION Chat.")).strip()[:8000]

    broker = _create_github_broker(int(installation.github_installation_id))
    try:
        await broker.create_task_branch(repo.full_name, head_branch, base_sha)
        commit_sha = await broker.commit_and_push_changes(
            repo.full_name,
            head_branch,
            pr_title,
            changed_files,
            deleted_files=deleted_files,
        )
        pr_res = await broker.create_draft_pr(
            repo.full_name,
            pr_title,
            pr_body,
            head_branch,
            base_branch=base_branch,
        )
    except httpx.HTTPStatusError as exc:
        gh_status = exc.response.status_code
        touches_workflow = any(
            str(path).replace("\\", "/").lstrip("/").startswith(".github/workflows/")
            for path in (*changed_files.keys(), *deleted_files)
        )
        if gh_status == 403 and touches_workflow:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "GitHub rejected pushing changes to .github/workflows/ (HTTP 403). "
                    "Your GitHub App installation currently lacks the 'Workflows: Read & write' permission. "
                    "Grant Workflows: Read & write in GitHub App Settings (and accept updated permissions on the repository), "
                    "or reject this proposal and ask ORION to fix application/dependency files only."
                ),
            ) from exc
        if gh_status == 403:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "GitHub rejected opening the Draft PR (HTTP 403). "
                    "Verify that your GitHub App installation has Contents: Read & write and Pull requests: Read & write on this repository."
                ),
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"GitHub API returned HTTP {gh_status} while pushing branch or opening Draft PR.",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to reach GitHub while opening Draft PR: {exc}",
        ) from exc

    proposal["status"] = "opened"
    proposal["title"] = pr_title
    proposal["body"] = pr_body
    proposal["pr_number"] = pr_res.get("number")
    proposal["pr_url"] = pr_res.get("html_url")
    proposal["commit_sha"] = commit_sha
    proposal["decided_by"] = user.id
    proposal["decided_at"] = now_iso
    verification["draft_pr_proposal"] = proposal
    verification.pop("draft_pr_payload_encrypted", None)
    msg.verification_json = verification

    db.add(
        AuditEvent(
            workspace_id=session.workspace_id,
            repo_id=repo.id,
            actor_type="user",
            actor_id=user.id,
            action="chat.draft_pr.opened",
            decision="allowed",
            metadata_json={
                "session_id": session.id,
                "message_id": msg.id,
                "repo": repo.full_name,
                "head_branch": head_branch,
                "pr_number": pr_res.get("number"),
                "pr_url": pr_res.get("html_url"),
            },
        )
    )
    await db.commit()
    await db.refresh(msg)
    return _serialize_message(msg)


class ChangedFileResponse(BaseModel):
    path: str
    old_path: str | None = None
    status: Literal["added", "modified", "deleted", "renamed"]
    additions: int
    deletions: int
    binary: bool = False
    patch: str = ""
    truncated: bool = False


class SessionChangesResponse(BaseModel):
    session_id: str
    available: bool
    reason: str | None = None
    # "workspace" = live git diff; "proposal" = the diff saved with the Draft PR proposal.
    source: Literal["workspace", "proposal"] = "workspace"
    partial: bool = False
    # Branches of the newest Draft PR proposal in this session, when there is one.
    head_branch: str | None = None
    base_branch: str | None = None
    files: list[ChangedFileResponse] = Field(default_factory=list)
    additions: int = 0
    deletions: int = 0
    files_omitted: bool = False


async def _proposal_branches(db: AsyncSession, session_id: str) -> tuple[str | None, str | None]:
    rows = await db.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.created_at.desc())
    )
    for message in rows.scalars():
        verification = message.verification_json if isinstance(message.verification_json, dict) else {}
        proposal = verification.get("draft_pr_proposal")
        if isinstance(proposal, dict) and proposal.get("head_branch"):
            base = proposal.get("base_branch")
            return str(proposal["head_branch"]), str(base) if base else None
    return None, None


async def _saved_proposal_changes(db: AsyncSession, session_id: str) -> SessionChangesResponse | None:
    """Diff saved with the newest Draft PR proposal, used when the live workspace is gone."""
    rows = await db.execute(
        select(Message).where(Message.session_id == session_id).order_by(Message.created_at.desc())
    )
    for message in rows.scalars():
        verification = message.verification_json if isinstance(message.verification_json, dict) else {}
        proposal = verification.get("draft_pr_proposal")
        if not isinstance(proposal, dict):
            continue
        diff_text = ""
        partial = bool(proposal.get("diff_truncated"))
        encrypted = verification.get("draft_pr_payload_encrypted")
        if isinstance(encrypted, str) and encrypted:
            try:
                full = json.loads(decrypt_token(encrypted)).get("diff")
            except Exception:
                full = None
            if isinstance(full, str) and full.strip():
                diff_text, partial = full, False
        if not diff_text:
            diff_text = str(proposal.get("diff_preview") or "")
        if not diff_text.strip():
            continue
        files, omitted = parse_unified_diff(diff_text)
        if not files:
            continue
        head_branch, base_branch = await _proposal_branches(db, session_id)
        return SessionChangesResponse(
            session_id=session_id,
            available=True,
            source="proposal",
            partial=partial,
            head_branch=head_branch,
            base_branch=base_branch,
            files=[ChangedFileResponse(**asdict(f)) for f in files],
            additions=sum(f.additions for f in files),
            deletions=sum(f.deletions for f in files),
            files_omitted=omitted,
        )
    return None


@router.get("/{session_id}/changes", response_model=SessionChangesResponse)
async def get_session_changes(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SessionChangesResponse:
    """Per-file git diff of the session workspace, for the Changes panel (read-only)."""
    session = await db.get(Session, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    await _verify_session_access(session, user, db, min_role=UserRole.VIEWER)

    service = get_optional_sandbox_service()
    if service is None:
        saved = await _saved_proposal_changes(db, session_id)
        if saved is not None:
            return saved
        return SessionChangesResponse(
            session_id=session_id,
            available=False,
            reason="Sandbox execution is disabled in this deployment, so no workspace changes can be shown.",
        )
    sandbox_id = service._sessions.get(session_id) or session.sandbox_id
    if not sandbox_id or sandbox_id not in service.adapter.active_sandboxes:
        saved = await _saved_proposal_changes(db, session_id)
        if saved is not None:
            return saved
        return SessionChangesResponse(
            session_id=session_id,
            available=False,
            reason="The workspace for this conversation is no longer open, so its changes can't be shown.",
        )
    try:
        diff_text = await service.get_diff(sandbox_id)
    except Exception:
        logging.getLogger("orion_api.sessions").exception("Could not compute the workspace diff")
        raise HTTPException(status_code=502, detail="Could not read the workspace changes.") from None

    files, omitted = parse_unified_diff(diff_text)
    head_branch, base_branch = await _proposal_branches(db, session_id)
    return SessionChangesResponse(
        session_id=session_id,
        available=True,
        head_branch=head_branch,
        base_branch=base_branch,
        files=[ChangedFileResponse(**asdict(f)) for f in files],
        additions=sum(f.additions for f in files),
        deletions=sum(f.deletions for f in files),
        files_omitted=omitted,
    )


@router.get("/{session_id}/stream")
async def stream_session(
    session_id: str,
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Server-Sent Events (SSE) stream for interactive session progress with reconnection support."""
    sess_res = await db.execute(select(Session).where(Session.id == session_id))
    session = sess_res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    await _verify_session_access(session, user, db, min_role=UserRole.VIEWER)

    async def event_generator() -> AsyncGenerator[str, None]:
        conn_payload = json.dumps({"session_id": session_id, "status": "connected", "mode": session.mode})
        yield f"id: 0\nevent: connected\ndata: {conn_payload}\n\n"

        event_seq = 1
        max_duration_seconds = 180  # Stream bounded to 3 minutes before graceful reconnect
        start_time = time.time()

        while (time.time() - start_time) < max_duration_seconds:
            await asyncio.sleep(2)
            # Send periodic heartbeat
            ping_data = json.dumps({"session_id": session_id, "time": datetime.utcnow().isoformat()})
            yield f"id: {event_seq}\nevent: ping\ndata: {ping_data}\n\n"
            event_seq += 1

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
