"""API routes for interactive developer sessions and conversation messages."""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncGenerator
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime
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
from orion_api.services.diff_parser import parse_unified_diff
from orion_api.services.provider_credentials import load_workspace_provider_credentials
from orion_api.services.repository_source import RepositorySource, RepositorySourceError, session_source
from orion_api.services.sandbox_service import get_sandbox_service
from orion_contracts.models import UserRole
from orion_orchestrator.agent_runtime import AgentExecutionRuntime, ImageInputError
from orion_orchestrator.providers.scoped import build_workspace_registry
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])
logger = logging.getLogger(__name__)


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
    return AgentExecutionRuntime(
        registry=reg,
        allow_env_fallback=allow_env,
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
    created_at: datetime
    updated_at: datetime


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
    return [
        SessionResponse(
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
            created_at=s.created_at,
            updated_at=s.updated_at,
        )
        for s in sessions
    ]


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
    if source is None:
        sandbox_id = await get_sandbox_service().ensure_session_sandbox(session_id)

    initial_images = validate_images(body.initial_attachments)
    title = body.title
    if title == "New Session" and (body.initial_prompt or initial_images):
        first_line = (body.initial_prompt or "").strip().split("\n")[0][:45]
        title = first_line or ("Image" if initial_images else "New Session")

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
            return SessionResponse(
                id=session.id,
                workspace_id=session.workspace_id,
                repo_id=session.repo_id,
                user_id=session.user_id,
                title=session.title,
                model=session.model,
                mode=session.mode,
                permission_profile=session.permission_profile,
                status=session.status,
                sandbox_id=session.sandbox_id,
                pinned_commit_sha=session.pinned_commit_sha,
                created_at=session.created_at,
                updated_at=session.updated_at,
            )

        # Run real multi-turn agent reasoning and LLM completion
        try:
            repo_context = source.context() if source else None

            runtime = await _workspace_runtime(session.workspace_id, db)
            personalization = await _load_personalization_context(user.id, session.workspace_id, db)
            agent_permissions = await _load_workspace_agent_permissions(session.workspace_id, db)
            live_run = live_activity.start_run(session_id, user.id)
            try:
                turn_res = await runtime.run_turn(
                    session_id=session_id,
                    user_prompt=initial_text.strip() or "Please look at the attached image(s).",
                    history=[],
                    model=session.model,
                    mode=session.mode,
                    repo_context=repo_context,
                    repository_source=source,
                    personalization=personalization,
                    agent_permissions=agent_permissions,
                    images=model_images(initial_images),
                )
            finally:
                live_activity.finish_run(live_run)
            session.sandbox_id = runtime.sandbox_service._sessions.get(session.id)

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
                verification_json=turn_res.verification,
            )
            db.add(agent_msg)
        except RepositorySourceError as exc:
            await db.rollback()
            raise exc.http_error() from exc
        except ImageInputError as exc:
            await db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except Exception as exc:
            if source is not None:
                await db.rollback()
                raise RepositorySourceError("REPOSITORY_AGENT_FAILED", "Repository analysis stopped before completion.", 502, error_type=type(exc).__name__).http_error() from exc
            import logging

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

    return SessionResponse(
        id=session.id,
        workspace_id=session.workspace_id,
        repo_id=session.repo_id,
        user_id=session.user_id,
        title=session.title,
        model=session.model,
        mode=session.mode,
        permission_profile=session.permission_profile,
        status=session.status,
        sandbox_id=session.sandbox_id,
        pinned_commit_sha=session.pinned_commit_sha,
        created_at=session.created_at,
        updated_at=session.updated_at,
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

    return SessionResponse(
        id=session.id,
        workspace_id=session.workspace_id,
        repo_id=session.repo_id,
        user_id=session.user_id,
        title=session.title,
        model=session.model,
        mode=session.mode,
        permission_profile=session.permission_profile,
        status=session.status,
        sandbox_id=session.sandbox_id,
        pinned_commit_sha=session.pinned_commit_sha,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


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
    session.updated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(session)

    return SessionResponse(
        id=session.id,
        workspace_id=session.workspace_id,
        repo_id=session.repo_id,
        user_id=session.user_id,
        title=session.title,
        model=session.model,
        mode=session.mode,
        permission_profile=session.permission_profile,
        status=session.status,
        sandbox_id=session.sandbox_id,
        pinned_commit_sha=session.pinned_commit_sha,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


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
        sandbox_service = get_sandbox_service()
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

    try:
        source = await session_source(session, user, db)
    except RepositorySourceError as exc:
        raise exc.http_error() from exc

    images = validate_images(body.attachments)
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
        active_model = body.model.strip() if body.model and body.model.strip() else session.model
        if active_model != session.model:
            session.model = active_model
        live_run = live_activity.start_run(session_id, user.id)
        try:
            turn_res = await runtime.run_turn(
                session_id=session_id,
                user_prompt=body.content.strip() or "Please look at the attached image(s).",
                history=history,
                model=active_model,
                mode=session.mode,
                repo_context=repo_context,
                repository_source=source,
                personalization=personalization,
                agent_permissions=agent_permissions,
                images=model_images(images),
            )
        finally:
            live_activity.finish_run(live_run)
        session.sandbox_id = runtime.sandbox_service._sessions.get(session.id)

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
            verification_json=turn_res.verification,
        )
    except RepositorySourceError as exc:
        await db.rollback()
        raise exc.http_error() from exc
    except ImageInputError as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        import logging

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
    await db.commit()
    await db.refresh(assistant_msg)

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
    if isinstance(encrypted_payload, str) and encrypted_payload:
        payload = json.loads(decrypt_token(encrypted_payload))
    elif session.sandbox_id and session.sandbox_id in get_sandbox_service().adapter.active_sandboxes:
        payload = await get_sandbox_service().collect_git_changes(session.sandbox_id)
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

    service = get_sandbox_service()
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
