"""Authenticated REST API endpoints for ORION Persistent Engineering Memory (Geniffy)."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from orion_api.auth.dependencies import get_current_user, get_user_workspace_ids
from orion_api.config import get_settings
from orion_api.db.models import (
    MemoryConfiguration,
    MemoryOperationAudit,
    MemorySyncEvent,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.db.session import get_db
from orion_api.services.memory_store import (
    authorize_scope,
    delete_scope_space,
    enqueue_memory_sync_event,
    enqueue_session_handoff_event,
    ensure_memory_config,
    get_memory_service,
    process_pending_memory_sync_events,
    record_memory_audit,
    retrieve_authorized_context,
    summarize_sync_counts,
)
from orion_memory import (
    MemoryApprovalPolicy,
    MemoryEventType,
    MemoryScope,
    MemoryService,
    OrionMemoryError,
    StructuredHandoffPayload,
    VerificationStatus,
    build_repository_identity,
)
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/memory", tags=["memory"])
logger = logging.getLogger(__name__)
_INTEROPERABILITY_AGENTS = ("opencode", "codex", "antigravity", "kiro", "chatgpt")


class ScopeConfigOut(BaseModel):
    scope: Literal["user", "workspace", "repository"]
    owner_id: str
    space_id: str
    enabled: bool
    auto_retrieve: bool
    auto_save: bool
    approval_policy: str
    retention_days: int | None
    last_retrieval_at: datetime | None = None
    last_synced_at: datetime | None = None
    deletion_pending: bool = False
    deletion_error: str | None = None
    project_identity: dict[str, Any] | None = None


class MemoryStatusResponse(BaseModel):
    backend_enabled: bool
    configured: bool
    environment: str
    connected: bool
    circuit_open: bool
    connection_status: str
    detail: str | None = None
    last_retrieval_at: datetime | None = None
    last_synced_at: datetime | None = None
    sync_counts: dict[str, int]
    scopes: dict[str, ScopeConfigOut | None]
    project_identity: dict[str, Any] | None = None
    active_project_space: str | None = None
    interoperability: list[dict[str, Any]] = Field(default_factory=list)


class ScopeConfigPatch(BaseModel):
    scope: Literal["user", "workspace", "repository"]
    workspace_id: str | None = None
    repo_id: str | None = None
    enabled: bool | None = None
    auto_retrieve: bool | None = None
    auto_save: bool | None = None
    approval_policy: Literal["auto_verified_only", "auto_all_sanitized", "manual_approval"] | None = None
    retention_days: int | None = Field(default=None, ge=7, le=3650)


class CorrectMemoryRequest(BaseModel):
    workspace_id: str | None = None
    repo_id: str | None = None
    text: str = Field(..., min_length=8, max_length=4000)


class RetrySyncRequest(BaseModel):
    event_ids: list[str] | None = None
    workspace_id: str | None = None
    repo_id: str | None = None
    dispatch_now: bool = True
    wait_for_indexing: bool = False


class AskMemoryRequest(BaseModel):
    scope: Literal["user", "workspace", "repository"] = "repository"
    workspace_id: str | None = None
    repo_id: str | None = None
    question: str = Field(..., min_length=4, max_length=1000)


class HandoffCreateRequest(BaseModel):
    repo_id: str = Field(..., min_length=1)
    workspace_id: str | None = None
    session_id: str | None = None
    branch: str = Field(default="main", max_length=120)
    commit_sha: str | None = Field(default=None, max_length=64)
    context: str = Field(default="", max_length=2500)
    objective: str = Field(default="", max_length=2000)
    completed: str = Field(default="", max_length=2500)
    decisions: str = Field(default="", max_length=2000)
    evidence: str = Field(default="No test output recorded.", max_length=1500)
    unresolved: str = Field(default="", max_length=1500)
    next_actions: str = Field(default="", max_length=2000)
    source_agent: Literal["orion", "opencode", "codex", "antigravity", "kiro", "chatgpt"] = "orion"
    destination_agent: str = Field(default="all-agents", max_length=80)
    task_id: str | None = Field(default=None, max_length=128)
    # Legacy compatibility fields
    done: str = Field(default="", max_length=2000)
    next_steps: str = Field(default="", max_length=2000)
    broken: str = Field(default="", max_length=1500)
    failed_approaches: str = Field(default="", max_length=1500)
    verified_knowledge: str = Field(default="", max_length=2000)
    files_changed: list[str] = Field(default_factory=list, max_length=20)
    verified: bool | None = None
    dispatch_now: bool = True
    wait_for_indexing: bool = False

    @model_validator(mode="after")
    def _validate_handoff_content(self) -> "HandoffCreateRequest":
        if not (self.completed or self.done).strip():
            raise ValueError("Either 'completed' or legacy 'done' is required.")
        if not (self.next_actions or self.next_steps).strip():
            raise ValueError("Either 'next_actions' or legacy 'next_steps' is required.")
        return self


class ExchangeMarkerRequest(BaseModel):
    repo_id: str = Field(..., min_length=1)
    workspace_id: str | None = None
    agent_source: Literal["orion", "opencode", "codex", "antigravity", "kiro", "chatgpt"] = "orion"
    destination_agent: str = Field(default="all-agents", max_length=80)
    marker: str = Field(..., min_length=6, max_length=160)
    content: str = Field(default="", max_length=1200)
    task_id: str | None = Field(default=None, max_length=128)
    dispatch_now: bool = True
    wait_for_indexing: bool = False


class SessionSaveRequest(BaseModel):
    scope: Literal["user", "workspace", "repository"] = "repository"
    workspace_id: str | None = None
    repo_id: str | None = None
    session_id: str = Field(..., min_length=1, max_length=120)
    title: str = Field(default="ORION agent session", max_length=160)
    messages: list[dict[str, Any]] = Field(..., min_length=1, max_length=200)


class CrossAgentDemoRequest(BaseModel):
    repo_id: str = Field(..., min_length=1)
    workspace_id: str | None = None
    issue_title: str = Field(default="Fix connection pool timeout under async load", min_length=6, max_length=160)
    wait_for_indexing: bool = True


class ExportMemoryRequest(BaseModel):
    scope: Literal["user", "workspace", "repository"] = "user"
    workspace_id: str | None = None
    repo_id: str | None = None


class DeleteScopeRequest(BaseModel):
    confirmation: str = Field(..., min_length=4, max_length=100)
    workspace_id: str | None = None
    repo_id: str | None = None


class SkillOutcomeRequest(BaseModel):
    scope: Literal["user", "workspace", "repository"] = "repository"
    workspace_id: str | None = None
    repo_id: str | None = None
    helped: bool = True


class SkillMutationRequest(BaseModel):
    scope: Literal["user", "workspace", "repository"] = "repository"
    workspace_id: str | None = None
    repo_id: str | None = None


class IntentionUpdateRequest(BaseModel):
    scope: Literal["user", "workspace", "repository"] = "repository"
    workspace_id: str | None = None
    repo_id: str | None = None
    status: Literal["done", "open", "dismissed"] = "done"


def _serialize_cfg(cfg: MemoryConfiguration) -> ScopeConfigOut:
    cfg_json = cfg.config_json if isinstance(cfg.config_json, dict) else {}
    identity = cfg_json.get("project_identity") if isinstance(cfg_json.get("project_identity"), dict) else None
    return ScopeConfigOut(
        scope=cfg.scope,  # type: ignore[arg-type]
        owner_id=cfg.owner_id,
        space_id=cfg.space_id,
        enabled=cfg.enabled,
        auto_retrieve=cfg.auto_retrieve,
        auto_save=cfg.auto_save,
        approval_policy=cfg.approval_policy,
        retention_days=cfg.retention_days,
        last_retrieval_at=cfg.last_retrieval_at,
        last_synced_at=cfg.last_synced_at,
        deletion_pending=cfg.deletion_pending,
        deletion_error=cfg.deletion_error,
        project_identity=identity,
    )


def _translate_auth_error(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


async def _build_interoperability(
    *,
    db: AsyncSession,
    repo_id: str | None,
    health: Any,
    project_space_id: str | None,
    memory_service: MemoryService | None = None,
) -> list[dict[str, Any]]:
    """Returns truthful per-agent interoperability status.

    ORION verifies its own Geniffy SDK connection and combines synced exchange-marker rows
    with live provenance in the active shared project space. External agents write to that
    space through configured MCP servers, so their sources carry ``agent_source`` labels even
    when direct MCP writes never created an ORION sync-event row. If the shared-space lookup
    fails, ORION falls back to its own synced markers and never fabricates ``connected``.
    ChatGPT's official plugin uses browser OAuth and reaches only the owner's personal memory,
    so it remains ``blocked_by_external_configuration`` until real shared-space provenance exists.
    """
    sync_agents: set[str] = set()
    if repo_id:
        rows = (
            await db.execute(
                select(MemorySyncEvent).where(
                    MemorySyncEvent.repo_id == repo_id,
                    MemorySyncEvent.event_type == MemoryEventType.EXCHANGE_MARKER.value,
                    MemorySyncEvent.status == "SYNCED",
                )
            )
        ).scalars().all()
        for row in rows:
            labels = row.labels_json if isinstance(row.labels_json, dict) else {}
            agent = str(labels.get("agent_source") or "").strip().lower()
            if agent:
                sync_agents.add(agent)

    space_agents: set[str] = set()
    if project_space_id and memory_service is not None:
        try:
            space_agents = await memory_service.detect_agent_provenance(
                space_id=project_space_id,
                agents=_INTEROPERABILITY_AGENTS,
            )
        except Exception:
            logger.warning(
                "Shared-space agent provenance lookup failed; using synced exchange markers only.",
                exc_info=True,
            )
            space_agents = set()

    observed_agents = sync_agents | space_agents

    def _agent_state(agent: str, display_name: str, unverified_detail: str) -> tuple[bool, str]:
        verified = agent in observed_agents
        if not verified:
            return False, unverified_detail
        in_sync = agent in sync_agents
        in_space = agent in space_agents
        if in_sync and in_space:
            detail = (
                f"Synced exchange marker and shared-space source provenance "
                f"(agent_source={agent}) authored by {display_name} observed."
            )
        elif in_space:
            detail = (
                f"Shared-space source provenance (agent_source={agent}) authored by "
                f"{display_name} observed in the active project space."
            )
        else:
            detail = (
                f"Synced exchange marker authored by {display_name} observed in ORION sync events."
            )
        return True, detail

    orion_status = "connected" if health.connected else ("degraded" if health.enabled else "disabled")
    opencode_verified, opencode_detail = _agent_state(
        "opencode",
        "OpenCode",
        "Configure OpenCode's Geniffy MCP server with a space-limited key for this "
        "project space (scripts/create_geniffy_space_key.py) and confirm with an exchange marker "
        "or shared-space source carrying agent_source=opencode.",
    )
    codex_verified, codex_detail = _agent_state(
        "codex",
        "Codex",
        "Configure Codex's geniffy-orion MCP server with a space-limited key for this "
        "project space, disable the personal-memory Geniffy plugin for ORION work, and confirm "
        "with an exchange marker or shared-space source carrying agent_source=codex.",
    )
    antigravity_verified, antigravity_detail = _agent_state(
        "antigravity",
        "Antigravity",
        "Configure Antigravity's geniffy-orion MCP server in ~/.gemini/config/mcp_config.json "
        "with a space-limited key for this project space and confirm with an exchange marker or "
        "shared-space source carrying agent_source=antigravity.",
    )
    kiro_verified, kiro_detail = _agent_state(
        "kiro",
        "Kiro",
        "Configure Kiro's geniffy-orion MCP server in ~/.kiro/settings/mcp.json "
        "with ${GENIFFY_PROJECT_MCP_KEY} and confirm with an exchange marker or shared-space "
        "source carrying agent_source=kiro.",
    )
    chatgpt_verified, chatgpt_detail = _agent_state(
        "chatgpt",
        "ChatGPT",
        "ChatGPT's official Geniffy plugin uses browser OAuth, which reaches only the "
        "owner's personal memory and exposes no space argument; an explicit bridge/relay is "
        "required to reach this project space. Confirm with a shared-space exchange marker or "
        "source carrying agent_source=chatgpt.",
    )
    return [
        {
            "agent": "orion",
            "channel": "geniffy_sdk",
            "status": orion_status,
            "verified": bool(health.connected),
            "detail": health.detail or ("Live Geniffy SDK health check passed." if health.connected else health.status),
            "project_space": project_space_id,
        },
        {
            "agent": "opencode",
            "channel": "geniffy_mcp",
            "status": "connected" if opencode_verified else "user_action_required",
            "verified": opencode_verified,
            "detail": opencode_detail,
            "project_space": project_space_id,
        },
        {
            "agent": "codex",
            "channel": "geniffy_mcp",
            "status": "connected" if codex_verified else "user_action_required",
            "verified": codex_verified,
            "detail": codex_detail,
            "project_space": project_space_id,
        },
        {
            "agent": "antigravity",
            "channel": "geniffy_mcp",
            "status": "connected" if antigravity_verified else "user_action_required",
            "verified": antigravity_verified,
            "detail": antigravity_detail,
            "project_space": project_space_id,
        },
        {
            "agent": "kiro",
            "channel": "geniffy_mcp",
            "status": "connected" if kiro_verified else "user_action_required",
            "verified": kiro_verified,
            "detail": kiro_detail,
            "project_space": project_space_id,
        },
        {
            "agent": "chatgpt",
            "channel": "geniffy_mcp",
            "status": "connected" if chatgpt_verified else "blocked_by_external_configuration",
            "verified": chatgpt_verified,
            "detail": chatgpt_detail,
            "project_space": project_space_id,
        },
    ]


def _project_identity_for(
    *,
    repo: Repository | None,
    cfg: MemoryConfiguration | None,
    environment: str,
) -> dict[str, Any] | None:
    if repo is None or cfg is None:
        return None
    identity = build_repository_identity(
        orion_repository_id=repo.id,
        repository_name=repo.full_name,
        github_repository_id=repo.github_repo_id,
        environment=environment,
        geniffy_space_id=cfg.space_id,
    )
    return identity.model_dump(mode="json")


async def _load_authorized_configs(
    db: AsyncSession,
    *,
    user: User,
    workspace_id: str | None,
    repo_id: str | None,
) -> tuple[dict[str, ScopeConfigOut | None], str | None, str | None]:
    scopes: dict[str, ScopeConfigOut | None] = {"user": None, "workspace": None, "repository": None}

    ucfg = await ensure_memory_config(db, scope=MemoryScope.USER, owner_id=user.id)
    scopes["user"] = _serialize_cfg(ucfg)

    resolved_ws_id = workspace_id
    if not resolved_ws_id:
        ws_ids = sorted(await get_user_workspace_ids(user.id, db))
        resolved_ws_id = ws_ids[0] if ws_ids else None

    if resolved_ws_id:
        try:
            ws_owner, _, _, _ = await authorize_scope(
                db, user=user, scope=MemoryScope.WORKSPACE, workspace_id=resolved_ws_id
            )
            wcfg = await ensure_memory_config(
                db, scope=MemoryScope.WORKSPACE, owner_id=ws_owner, workspace_id=ws_owner
            )
            scopes["workspace"] = _serialize_cfg(wcfg)
        except Exception:
            resolved_ws_id = None

    resolved_repo_id = repo_id
    if resolved_repo_id:
        try:
            r_owner, r_ws, _, _ = await authorize_scope(
                db,
                user=user,
                scope=MemoryScope.REPOSITORY,
                workspace_id=resolved_ws_id,
                repo_id=resolved_repo_id,
            )
            rcfg = await ensure_memory_config(
                db, scope=MemoryScope.REPOSITORY, owner_id=r_owner, workspace_id=r_ws, repo_id=r_owner
            )
            scopes["repository"] = _serialize_cfg(rcfg)
        except Exception:
            resolved_repo_id = None

    return scopes, resolved_ws_id, resolved_repo_id


@router.get("/status", response_model=MemoryStatusResponse)
async def get_memory_status(
    workspace_id: str | None = Query(default=None),
    repo_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryStatusResponse:
    """Returns Geniffy connection health, scope settings, and synchronization metrics."""
    settings = get_settings()
    svc = get_memory_service(settings)
    health = await svc.health()

    scopes, resolved_ws_id, resolved_repo_id = await _load_authorized_configs(
        db, user=current_user, workspace_id=workspace_id, repo_id=repo_id
    )
    sync_counts = await summarize_sync_counts(
        db,
        user_id=current_user.id,
        workspace_id=resolved_ws_id,
        repo_id=resolved_repo_id,
    )

    retrieval_times = [c.last_retrieval_at for c in scopes.values() if c and c.last_retrieval_at]
    sync_times = [c.last_synced_at for c in scopes.values() if c and c.last_synced_at]

    repo_cfg = None
    repo_row = None
    if resolved_repo_id:
        repo_cfg = (
            await db.execute(
                select(MemoryConfiguration).where(
                    MemoryConfiguration.scope == MemoryScope.REPOSITORY.value,
                    MemoryConfiguration.owner_id == resolved_repo_id,
                )
            )
        ).scalar_one_or_none()
        repo_row = await db.get(Repository, resolved_repo_id)
    project_identity = _project_identity_for(
        repo=repo_row, cfg=repo_cfg, environment=health.environment
    )
    active_project_space = (
        (repo_cfg.space_id if repo_cfg is not None else None)
        or (scopes["workspace"].space_id if scopes.get("workspace") else None)
        or (scopes["user"].space_id if scopes.get("user") else None)
    )

    return MemoryStatusResponse(
        backend_enabled=health.enabled,
        configured=health.configured,
        environment=health.environment,
        connected=health.connected,
        circuit_open=health.circuit_open,
        connection_status=health.status,
        detail=health.detail,
        last_retrieval_at=max(retrieval_times) if retrieval_times else None,
        last_synced_at=max(sync_times) if sync_times else None,
        sync_counts=sync_counts,
        scopes=scopes,
        project_identity=project_identity,
        active_project_space=active_project_space,
        interoperability=await _build_interoperability(
            db=db,
            repo_id=resolved_repo_id,
            health=health,
            project_space_id=active_project_space,
            memory_service=svc,
        ),
    )


@router.get("/settings")
async def get_memory_settings(
    workspace_id: str | None = Query(default=None),
    repo_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns authorized per-scope Geniffy memory configurations."""
    settings = get_settings()
    scopes, resolved_ws_id, resolved_repo_id = await _load_authorized_configs(
        db, user=current_user, workspace_id=workspace_id, repo_id=repo_id
    )
    return {
        "backend_enabled": settings.geniffy_enabled,
        "configured": settings.geniffy_is_configured(),
        "environment": settings.geniffy_environment,
        "workspace_id": resolved_ws_id,
        "repo_id": resolved_repo_id,
        "scopes": {k: (v.model_dump() if v else None) for k, v in scopes.items()},
    }


@router.patch("/settings", response_model=ScopeConfigOut)
async def update_memory_settings(
    body: ScopeConfigPatch,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScopeConfigOut:
    """Updates persistent ORION memory policy for User, Workspace (admin), or Repository (admin)."""
    scope_enum = MemoryScope(body.scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
            require_write=(scope_enum != MemoryScope.USER),
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    cfg = await ensure_memory_config(
        db, scope=scope_enum, owner_id=owner_id, workspace_id=ws_id, repo_id=r_id
    )
    if body.enabled is not None:
        cfg.enabled = body.enabled
    if body.auto_retrieve is not None:
        cfg.auto_retrieve = body.auto_retrieve
    if body.auto_save is not None:
        cfg.auto_save = body.auto_save
    if body.approval_policy is not None:
        cfg.approval_policy = MemoryApprovalPolicy(body.approval_policy).value
    if body.retention_days is not None:
        cfg.retention_days = body.retention_days

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.settings.updated",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Updated settings for scope {scope_enum.value}",
    )
    await db.commit()
    await db.refresh(cfg)
    return _serialize_cfg(cfg)


async def _inspect_scope_route(
    db: AsyncSession,
    *,
    user: User,
    scope: MemoryScope,
    workspace_id: str | None,
    repo_id: str | None,
    q: str,
    limit: int,
    cursor: int,
) -> dict[str, Any]:
    try:
        owner_id, ws_id, r_id, repo_full_name = await authorize_scope(
            db,
            user=user,
            scope=scope,
            workspace_id=workspace_id,
            repo_id=repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    cfg = await ensure_memory_config(
        db, scope=scope, owner_id=owner_id, workspace_id=ws_id, repo_id=r_id
    )
    svc = get_memory_service()
    if not svc.client.enabled:
        return {
            "scope": scope.value,
            "space_id": cfg.space_id,
            "query": q,
            "briefing": "",
            "memories": [],
            "total": 0,
            "next_cursor": None,
            "highlights": None,
            "degraded": False,
            "error": "Geniffy memory integration is currently disabled.",
        }

    try:
        res = await svc.inspect_scope(
            scope=scope,
            owner_id=owner_id,
            query=q,
            limit=limit,
            cursor=cursor,
            repo_full_name=repo_full_name,
        )
        return {**res.model_dump(), "degraded": False, "error": None}
    except OrionMemoryError as exc:
        return {
            "scope": scope.value,
            "space_id": cfg.space_id,
            "query": q,
            "briefing": "",
            "memories": [],
            "total": 0,
            "next_cursor": None,
            "highlights": None,
            "degraded": True,
            "error": str(exc),
        }


@router.get("/user")
async def get_user_memories(
    q: str = Query(default="", max_length=250),
    limit: int = Query(default=25, ge=1, le=100),
    cursor: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Inspects or searches authenticated user's isolated memory space."""
    return await _inspect_scope_route(
        db,
        user=current_user,
        scope=MemoryScope.USER,
        workspace_id=None,
        repo_id=None,
        q=q,
        limit=limit,
        cursor=cursor,
    )


@router.get("/workspace")
async def get_workspace_memories(
    workspace_id: str | None = Query(default=None),
    q: str = Query(default="", max_length=250),
    limit: int = Query(default=25, ge=1, le=100),
    cursor: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Inspects or searches authorized workspace shared memory space."""
    return await _inspect_scope_route(
        db,
        user=current_user,
        scope=MemoryScope.WORKSPACE,
        workspace_id=workspace_id,
        repo_id=None,
        q=q,
        limit=limit,
        cursor=cursor,
    )


@router.get("/repository")
async def get_repository_memories(
    repo_id: str = Query(..., min_length=1),
    workspace_id: str | None = Query(default=None),
    q: str = Query(default="", max_length=250),
    limit: int = Query(default=25, ge=1, le=100),
    cursor: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Inspects or searches authorized repository memory space."""
    return await _inspect_scope_route(
        db,
        user=current_user,
        scope=MemoryScope.REPOSITORY,
        workspace_id=workspace_id,
        repo_id=repo_id,
        q=q,
        limit=limit,
        cursor=cursor,
    )


@router.get("/{scope}/items/{memory_id}")
async def fetch_memory_item(
    scope: Literal["user", "workspace", "repository"],
    memory_id: int,
    workspace_id: str | None = Query(default=None),
    repo_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Fetches full source evidence and history for one authorized memory item."""
    scope_enum = MemoryScope(scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=workspace_id,
            repo_id=repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    try:
        detail = await svc.fetch_memory(scope=scope_enum, owner_id=owner_id, memory_id=memory_id)
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.item.fetched",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Inspected memory #{memory_id}",
    )
    await db.commit()
    return detail.model_dump()


@router.patch("/{scope}/items/{memory_id}")
async def correct_memory_item(
    scope: Literal["user", "workspace", "repository"],
    memory_id: int,
    body: CorrectMemoryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Corrects a specific Geniffy memory item inside an authorized scope."""
    scope_enum = MemoryScope(scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
            require_write=(scope_enum != MemoryScope.USER),
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    try:
        result = await svc.correct_scope_memory(
            scope=scope_enum,
            owner_id=owner_id,
            memory_id=memory_id,
            corrected_text=body.text,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.item.corrected",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Corrected memory #{memory_id}",
    )
    await db.commit()
    return {"status": "corrected", "memory_id": memory_id, "result": result}


@router.delete("/{scope}/items/{memory_id}")
async def delete_memory_item(
    scope: Literal["user", "workspace", "repository"],
    memory_id: int,
    workspace_id: str | None = Query(default=None),
    repo_id: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Deletes a single Geniffy memory item inside an authorized scope."""
    scope_enum = MemoryScope(scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=workspace_id,
            repo_id=repo_id,
            require_write=(scope_enum != MemoryScope.USER),
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    try:
        await svc.delete_scope_memory(scope=scope_enum, owner_id=owner_id, memory_id=memory_id)
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.item.deleted",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Deleted memory #{memory_id}",
    )
    await db.commit()
    return {"status": "deleted", "memory_id": memory_id}


@router.get("/sync")
async def list_sync_activity(
    workspace_id: str | None = Query(default=None),
    repo_id: str | None = Query(default=None),
    event_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Lists authorized synchronization events and recent memory audits."""
    ws_ids = sorted(await get_user_workspace_ids(current_user.id, db))
    if workspace_id:
        if workspace_id not in ws_ids:
            raise HTTPException(status_code=403, detail="Workspace access denied.")
        allowed_ws = [workspace_id]
    else:
        allowed_ws = ws_ids

    if repo_id:
        repo = await db.get(Repository, repo_id)
        if repo is None or repo.workspace_id not in ws_ids:
            raise HTTPException(status_code=403, detail="Repository access denied.")

    scope_filters: list[Any] = [
        (MemorySyncEvent.scope == MemoryScope.USER.value) & (MemorySyncEvent.owner_id == current_user.id)
    ]
    if allowed_ws:
        scope_filters.append(
            (MemorySyncEvent.scope == MemoryScope.WORKSPACE.value)
            & (MemorySyncEvent.owner_id.in_(allowed_ws))
        )
        scope_filters.append(
            (MemorySyncEvent.scope == MemoryScope.REPOSITORY.value)
            & (MemorySyncEvent.workspace_id.in_(allowed_ws))
        )

    stmt = select(MemorySyncEvent).where(or_(*scope_filters))
    if repo_id:
        stmt = stmt.where(MemorySyncEvent.repo_id == repo_id)
    if event_status:
        stmt = stmt.where(MemorySyncEvent.status == event_status.upper())

    events = (
        await db.scalars(stmt.order_by(desc(MemorySyncEvent.created_at)).offset(offset).limit(limit))
    ).all()

    audit_filters: list[Any] = [
        (MemoryOperationAudit.scope == MemoryScope.USER.value)
        & (MemoryOperationAudit.owner_id == current_user.id)
    ]
    if allowed_ws:
        audit_filters.append(MemoryOperationAudit.workspace_id.in_(allowed_ws))

    audits = (
        await db.scalars(
            select(MemoryOperationAudit)
            .where(or_(*audit_filters))
            .order_by(desc(MemoryOperationAudit.created_at))
            .limit(20)
        )
    ).all()

    return {
        "events": [
            {
                "id": e.id,
                "scope": e.scope,
                "owner_id": e.owner_id,
                "workspace_id": e.workspace_id,
                "repo_id": e.repo_id,
                "event_type": e.event_type,
                "source_ref": e.source_ref,
                "title": e.title,
                "status": e.status,
                "attempt_count": e.attempt_count,
                "last_error": e.last_error,
                "created_at": e.created_at,
                "last_attempted_at": e.last_attempted_at,
                "synced_at": e.synced_at,
            }
            for e in events
        ],
        "audits": [
            {
                "id": a.id,
                "scope": a.scope,
                "operation": a.operation,
                "status": a.status,
                "detail": a.detail,
                "created_at": a.created_at,
            }
            for a in audits
        ],
    }


@router.post("/sync/retry")
async def retry_sync_events(
    body: RetrySyncRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Re-queues FAILED / DEAD_LETTER / AWAITING_APPROVAL events inside authorized scopes."""
    ws_ids = sorted(await get_user_workspace_ids(current_user.id, db))
    if body.workspace_id and body.workspace_id not in ws_ids:
        raise HTTPException(status_code=403, detail="Workspace access denied.")
    if body.repo_id:
        repo = await db.get(Repository, body.repo_id)
        if repo is None or repo.workspace_id not in ws_ids:
            raise HTTPException(status_code=403, detail="Repository access denied.")

    stmt = select(MemorySyncEvent).where(
        MemorySyncEvent.status.in_(["FAILED", "DEAD_LETTER", "AWAITING_APPROVAL", "PENDING"])
    )
    if body.event_ids:
        stmt = stmt.where(MemorySyncEvent.id.in_(body.event_ids))
    if body.workspace_id:
        stmt = stmt.where(MemorySyncEvent.workspace_id == body.workspace_id)
    if body.repo_id:
        stmt = stmt.where(MemorySyncEvent.repo_id == body.repo_id)

    # Retrying/approving shared workspace or repository memory requires admin/owner role.
    # Plain members may only retry their own personal memory events.
    admin_ws = set(
        (
            await db.scalars(
                select(WorkspaceMember.workspace_id)
                .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                .where(
                    WorkspaceMember.user_id == current_user.id,
                    WorkspaceMember.role.in_(("owner", "admin")),
                    Workspace.disabled_at.is_(None),
                )
            )
        ).all()
    )
    auth_filters: list[Any] = [
        (MemorySyncEvent.scope == MemoryScope.USER.value) & (MemorySyncEvent.owner_id == current_user.id)
    ]
    if admin_ws:
        auth_filters.append(
            (MemorySyncEvent.scope == MemoryScope.WORKSPACE.value)
            & (MemorySyncEvent.owner_id.in_(admin_ws))
        )
        auth_filters.append(
            (MemorySyncEvent.scope == MemoryScope.REPOSITORY.value)
            & (MemorySyncEvent.workspace_id.in_(admin_ws))
        )
    stmt = stmt.where(or_(*auth_filters))

    candidates = (await db.scalars(stmt.limit(50))).all()
    now = datetime.utcnow()
    requeued = 0
    requeued_ids: list[str] = []
    for ev in candidates:
        ev.status = "PENDING"
        ev.next_retry_at = now
        ev.attempt_count = 0 if ev.attempt_count >= 5 else ev.attempt_count
        requeued += 1
        requeued_ids.append(ev.id)

    await record_memory_audit(
        db,
        scope=MemoryScope.REPOSITORY if body.repo_id else (MemoryScope.WORKSPACE if body.workspace_id else MemoryScope.USER),
        owner_id=body.repo_id or body.workspace_id or current_user.id,
        operation="memory.sync.retry",
        status="queued",
        user_id=current_user.id,
        workspace_id=body.workspace_id,
        repo_id=body.repo_id,
        detail=f"Re-queued {requeued} memory synchronization event(s).",
    )
    await db.commit()

    dispatch_summary: dict[str, int] | None = None
    if body.dispatch_now and requeued > 0 and get_settings().geniffy_enabled:
        dispatch_summary = await process_pending_memory_sync_events(
            db,
            limit=min(25, requeued),
            event_ids=requeued_ids[:25],
            wait_for_indexing=body.wait_for_indexing,
        )
        await db.commit()

    return {"requeued": requeued, "dispatch": dispatch_summary}


@router.post("/ask")
async def ask_memory_question(
    body: AskMemoryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Answers a repository/workspace/user engineering question grounded in Geniffy memory."""
    scope_enum = MemoryScope(body.scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    if not svc.client.enabled:
        raise HTTPException(status_code=503, detail="Geniffy memory is disabled.")
    try:
        ans = await svc.ask_scope(scope=scope_enum, owner_id=owner_id, question=body.question)
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.ask",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Asked grounded memory question in {scope_enum.value}",
    )
    await db.commit()
    return ans


@router.post("/handoff")
async def create_session_handoff(
    body: HandoffCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Saves a seven-section structured engineering handoff to the shared Geniffy project space."""
    try:
        owner_id, ws_id, r_id, repo_full_name = await authorize_scope(
            db,
            user=current_user,
            scope=MemoryScope.REPOSITORY,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    repo_row = await db.get(Repository, owner_id)
    svc = get_memory_service()
    identity = build_repository_identity(
        orion_repository_id=owner_id,
        repository_name=repo_full_name or owner_id,
        github_repository_id=repo_row.github_repo_id if repo_row else None,
        environment=svc.client.environment,
    )
    ver_status = (
        VerificationStatus.VERIFIED
        if body.verified is True
        else (VerificationStatus.FAILED if body.verified is False else VerificationStatus.HISTORICAL)
    )
    handoff = StructuredHandoffPayload(
        repository=repo_full_name or owner_id,
        branch=body.branch,
        commit_sha=body.commit_sha,
        session_id=body.session_id,
        context=body.context,
        objective=body.objective,
        completed=body.completed or body.done,
        decisions=body.decisions or body.failed_approaches,
        evidence=body.evidence or body.verified_knowledge,
        unresolved=body.unresolved or body.broken,
        next_actions=body.next_actions or body.next_steps,
        source_agent=body.source_agent,
        destination_agent=body.destination_agent,
        project_id=identity.project_id,
        repository_id=identity.repository_id,
        repository_url=identity.repository_url,
        task_id=body.task_id,
        files_changed=body.files_changed,
        verified_knowledge=body.verified_knowledge,
        verification_status=ver_status,
    )
    event_row = await enqueue_session_handoff_event(
        db,
        repo_id=owner_id,
        repository=repo_full_name or owner_id,
        handoff=handoff,
        user_id=current_user.id,
        workspace_id=ws_id,
    )
    if event_row is None:
        raise HTTPException(
            status_code=400,
            detail="Handoff rejected by sanitization or repository memory is disabled/pending deletion.",
        )
    await db.commit()

    dispatch_summary: dict[str, int] | None = None
    if body.dispatch_now and get_settings().geniffy_enabled:
        dispatch_summary = await process_pending_memory_sync_events(
            db,
            limit=5,
            event_id=event_row.id,
            wait_for_indexing=body.wait_for_indexing,
        )
        await db.commit()
        await db.refresh(event_row)

    return {
        "event_id": event_row.id,
        "status": event_row.status,
        "space_id": event_row.space_id,
        "external_source_id": event_row.external_source_id,
        "last_error": event_row.last_error,
        "dispatch": dispatch_summary,
        "project_identity": identity.model_dump(mode="json"),
        "source_agent": handoff.source_agent if isinstance(handoff.source_agent, str) else handoff.source_agent.value,
        "destination_agent": handoff.destination_agent,
        "sections": [
            "Context",
            "Objective",
            "Completed",
            "Decisions",
            "Evidence",
            "Unresolved",
            "Next actions",
        ],
    }


@router.post("/exchange")
async def record_agent_exchange_marker(
    body: ExchangeMarkerRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Writes a unique cross-agent exchange marker into the authorized shared project space."""
    try:
        owner_id, ws_id, r_id, repo_full_name = await authorize_scope(
            db,
            user=current_user,
            scope=MemoryScope.REPOSITORY,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    marker = body.marker.strip()
    content = body.content.strip() or (
        f"Cross-agent exchange marker {marker} authored by {body.agent_source} "
        f"for {body.destination_agent}."
    )
    event_row = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=owner_id,
        requested_event_type=MemoryEventType.EXCHANGE_MARKER,
        source_ref=f"exchange:{body.agent_source}:{marker}"[:128],
        title=f"[Exchange Marker] {marker}"[:160],
        summary=content,
        repository=repo_full_name or owner_id,
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=owner_id,
        agent_source=body.agent_source,
        memory_type=MemoryEventType.EXCHANGE_MARKER.value,
        task_id=body.task_id,
        extra_labels={
            "exchange_marker": marker,
            "destination_agent": body.destination_agent,
        },
    )
    if event_row is None:
        raise HTTPException(
            status_code=400,
            detail="Exchange marker rejected by sanitization or repository memory is disabled/pending deletion.",
        )
    await db.commit()

    dispatch_summary: dict[str, int] | None = None
    if body.dispatch_now and get_settings().geniffy_enabled:
        dispatch_summary = await process_pending_memory_sync_events(
            db,
            limit=5,
            event_id=event_row.id,
            wait_for_indexing=body.wait_for_indexing,
        )
        await db.commit()
        await db.refresh(event_row)

    return {
        "event_id": event_row.id,
        "status": event_row.status,
        "space_id": event_row.space_id,
        "external_source_id": event_row.external_source_id,
        "last_error": event_row.last_error,
        "dispatch": dispatch_summary,
        "agent_source": body.agent_source,
        "destination_agent": body.destination_agent,
        "memory_type": MemoryEventType.EXCHANGE_MARKER.value,
        "marker": marker,
        "queued": event_row.status in {"PENDING", "PROCESSING", "FAILED"},
        "synced": event_row.status == "SYNCED",
    }


@router.post("/session/save")
async def save_agent_session(
    body: SessionSaveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Persists sanitized agent session turns into the authorized Geniffy space via session().save()."""
    scope_enum = MemoryScope(body.scope)
    try:
        owner_id, ws_id, r_id, repo_full_name = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    if not svc.client.enabled or (not svc.client.is_configured and svc.client._client_factory is None):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Geniffy is disabled or not configured; session was not persisted remotely.",
        )

    labels: dict[str, str] = {"agent_source": "orion", "memory_type": "session.transcript"}
    if r_id and repo_full_name:
        repo_row = await db.get(Repository, r_id)
        identity = build_repository_identity(
            orion_repository_id=r_id,
            repository_name=repo_full_name,
            github_repository_id=repo_row.github_repo_id if repo_row else None,
            environment=svc.client.environment,
        )
        labels.update(
            {
                "project_id": identity.project_id,
                "repository_id": identity.repository_id,
                "repository_name": identity.repository_name,
                "repository_url": identity.repository_url,
            }
        )
    try:
        result = await svc.save_session_messages(
            scope=scope_enum,
            owner_id=owner_id,
            session_id=body.session_id,
            messages=body.messages,
            title=body.title,
            labels=labels,
        )
    except OrionMemoryError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.session.saved",
        status="succeeded" if result.get("messages_saved") else "skipped",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Saved {result.get('messages_saved', 0)} session message(s) to Geniffy.",
    )
    await db.commit()
    return result


@router.post("/demo/cross-agent")
async def run_cross_agent_continuity_demo(
    body: CrossAgentDemoRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Executes a real two-session Geniffy continuity trace (never fabricates or uses Postgres history)."""
    try:
        owner_id, ws_id, r_id, repo_full_name = await authorize_scope(
            db,
            user=current_user,
            scope=MemoryScope.REPOSITORY,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    if not svc.client.enabled or (not svc.client.is_configured and svc.client._client_factory is None):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Geniffy continuity demo unavailable: GENIFFY_ENABLED is false or API key is missing.",
        )

    health = await svc.health()
    if not health.connected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Geniffy continuity demo unavailable: {health.detail or health.status}",
        )

    repo_name = repo_full_name or owner_id
    run_tag = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    agent_a_session = f"demo-agent-a-{run_tag}"
    agent_b_session = f"demo-agent-b-{run_tag}"

    # Agent A step 1: Record confirmed failed approach + verified fix + structured handoff
    ev_fail = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=owner_id,
        requested_event_type=MemoryEventType.REPAIR_FAILED,
        source_ref=f"{agent_a_session}:fail",
        title=f"[Demo Failed Approach] {body.issue_title[:90]}",
        summary=f"Agent A attempted naive retry loop for '{body.issue_title}', which caused connection exhaustion.",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=owner_id,
        repository=repo_name,
        root_cause="Pool size exhaustion from unbounded concurrent retries without NullPool/pool_pre_ping.",
        resolution="Disabling timeout limits increased hang duration and failed load tests.",
        verification="pytest tests/integration/test_pool.py failed (exit=1).",
        failed_command="pytest tests/integration/test_pool.py",
        session_id=agent_a_session,
        evidence={"tests_status": "failed", "tests_passed": False, "outcome": "failed"},
    )
    ev_ok = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=owner_id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref=f"{agent_a_session}:verified",
        title=f"[Demo Verified Fix] {body.issue_title[:90]}",
        summary="Bounded pool_pre_ping + explicit timeout=15s resolved async pool exhaustion and passed load verification.",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=owner_id,
        repository=repo_name,
        resolution="Enabled pool_pre_ping=True and bounded request timeout to 15s.",
        verification="pytest tests/integration/test_pool.py passed (12 passed).",
        session_id=agent_a_session,
        evidence={"tests_status": "passed", "tests_passed": True, "outcome": "verified"},
    )
    handoff = StructuredHandoffPayload(
        repository=repo_name,
        branch="main",
        session_id=agent_a_session,
        context=f"Agent A session {agent_a_session} reproduced and verified a fix for '{body.issue_title}'.",
        objective=f"Resolve '{body.issue_title}' safely and hand off verified knowledge to the next agent.",
        completed=f"Diagnosed and verified fix for '{body.issue_title}' in Agent A session {agent_a_session}.",
        decisions=(
            "Rejected unbounded retry loop (failed load test, exit=1); adopted pool_pre_ping=True with 15s timeout."
        ),
        unresolved="Staging worker env var documentation still needs timeout audit.",
        next_actions="Verify staging worker timeout config matches 15s pool policy and monitor metrics.",
        source_agent="orion",
        destination_agent="all-agents",
        done=f"Diagnosed and verified fix for '{body.issue_title}' in Agent A session {agent_a_session}.",
        next_steps="Verify staging worker timeout config matches 15s pool policy and monitor metrics.",
        broken="Staging worker env var documentation still needs timeout audit.",
        failed_approaches="Unbounded retry loop failed pytest integration load test (exit=1).",
        verified_knowledge="pool_pre_ping=True + 15s timeout eliminated pool drops with 12/12 tests passing.",
        evidence="pytest tests/integration/test_pool.py: 12 passed.",
        verification_status=VerificationStatus.VERIFIED,
    )
    ev_handoff = await enqueue_session_handoff_event(
        db,
        repo_id=owner_id,
        repository=repo_name,
        handoff=handoff,
        user_id=current_user.id,
        workspace_id=ws_id,
        source_ref=f"{agent_a_session}:handoff",
    )
    await db.commit()

    sync_res = await process_pending_memory_sync_events(
        db,
        limit=10,
        memory_service=svc,
        wait_for_indexing=body.wait_for_indexing,
        wait_timeout_seconds=25.0,
    )
    await db.commit()

    if sync_res.get("synced", 0) == 0:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Geniffy memory synchronization did not confirm remote writes; demo aborted without faking continuity.",
        )

    # Agent B step 2: Completely fresh session retrieving strictly via Geniffy (zero Postgres chat history)
    agent_b_ctx = await retrieve_authorized_context(
        db,
        task_query=body.issue_title,
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=owner_id,
        memory_service=svc,
    )
    return {
        "repository": repo_name,
        "provider_source": "geniffy",
        "space_id": agent_b_ctx.space_ids.get("repository"),
        "agent_a": {
            "session_id": agent_a_session,
            "failed_event_id": ev_fail.id if ev_fail else None,
            "verified_event_id": ev_ok.id if ev_ok else None,
            "handoff_event_id": ev_handoff.id if ev_handoff else None,
            "sync": sync_res,
        },
        "agent_b": {
            "session_id": agent_b_session,
            "conversation_history_reused": False,
            "briefing_present": agent_b_ctx.briefing_present,
            "briefing_preview": agent_b_ctx.briefing_preview,
            "memory_count": agent_b_ctx.memory_count,
            "failed_attempts_count": agent_b_ctx.failed_attempts_count,
            "verified_fixes_count": agent_b_ctx.verified_fixes_count,
            "handoffs_count": agent_b_ctx.handoffs_count,
            "sources": agent_b_ctx.sources_summary,
            "degraded": bool(agent_b_ctx.scopes_degraded),
            "degraded_reason": agent_b_ctx.degraded_reason,
            "prompt_block": agent_b_ctx.prompt_block,
        },
    }


@router.get("/usage")
async def get_memory_usage(
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Returns Geniffy monthly usage details if backend configured."""
    svc = get_memory_service()
    summary = await svc.usage()
    return summary.model_dump()


@router.post("/export")
async def export_memory_scope(
    body: ExportMemoryRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Exports authorized memories for portability using Geniffy's official export API."""
    scope_enum = MemoryScope(body.scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    if not svc.client.enabled or (not svc.client.is_configured and svc.client._client_factory is None):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Geniffy integration is disabled; no remote memories available to export.",
        )

    try:
        exported = await svc.export_scope(scope=scope_enum, owner_id=owner_id)
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.export",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Exported {scope_enum.value} memory space",
    )
    await db.commit()
    return {
        "scope": scope_enum.value,
        "owner_id": owner_id,
        "exported_at": datetime.utcnow().isoformat(),
        "data": exported,
    }


async def _delete_scope_handler(
    *,
    scope: MemoryScope,
    expected_confirmation: str,
    body: DeleteScopeRequest,
    user: User,
    db: AsyncSession,
) -> dict[str, Any]:
    if body.confirmation.strip() != expected_confirmation:
        raise HTTPException(
            status_code=422,
            detail=f"Type '{expected_confirmation}' exactly to confirm deletion.",
        )
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=user,
            scope=scope,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
            require_write=(scope != MemoryScope.USER),
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    ok, err = await delete_scope_space(
        db,
        scope=scope,
        owner_id=owner_id,
        user_id=user.id,
        workspace_id=ws_id,
        repo_id=r_id,
    )
    await db.commit()
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"External Geniffy deletion failed; retryable state preserved ({err}).",
        )
    return {"status": "deleted", "scope": scope.value, "owner_id": owner_id}


@router.delete("/user")
async def delete_user_memory(
    body: DeleteScopeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await _delete_scope_handler(
        scope=MemoryScope.USER,
        expected_confirmation="DELETE USER MEMORY",
        body=body,
        user=current_user,
        db=db,
    )


@router.delete("/workspace")
async def delete_workspace_memory(
    body: DeleteScopeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await _delete_scope_handler(
        scope=MemoryScope.WORKSPACE,
        expected_confirmation="DELETE WORKSPACE MEMORY",
        body=body,
        user=current_user,
        db=db,
    )


@router.delete("/repository")
async def delete_repository_memory(
    body: DeleteScopeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await _delete_scope_handler(
        scope=MemoryScope.REPOSITORY,
        expected_confirmation="DELETE REPOSITORY MEMORY",
        body=body,
        user=current_user,
        db=db,
    )


async def _repo_project_name(db: AsyncSession, repo_id: str | None) -> str | None:
    if not repo_id:
        return None
    repo_row = await db.get(Repository, repo_id)
    return repo_row.full_name if repo_row else None


@router.get("/skills")
async def list_scope_skills(
    scope: Literal["user", "workspace", "repository"] = Query(default="repository"),
    workspace_id: str | None = Query(default=None),
    repo_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Lists active, retired, and monthly-outcome metrics for Geniffy Skills in an authorized scope."""
    scope_enum = MemoryScope(scope)
    try:
        owner_id, _, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=workspace_id,
            repo_id=repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    project = await _repo_project_name(db, r_id)
    try:
        snapshot = await svc.get_skills_overview(
            scope=scope_enum,
            owner_id=owner_id,
            project=project,
            limit=limit,
        )
        return snapshot.model_dump()
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc


@router.post("/skills/{skill_id}/outcome")
async def record_skill_outcome(
    skill_id: int,
    body: SkillOutcomeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Records whether a Geniffy repair skill helped resolve an issue."""
    scope_enum = MemoryScope(body.scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
            require_write=(scope_enum != MemoryScope.USER),
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    if not svc.client.enabled or (not svc.client.is_configured and svc.client._client_factory is None):
        raise HTTPException(status_code=503, detail="Geniffy memory integration is disabled.")
    try:
        result = await svc.client.record_skill_outcome(
            space_id=svc.space_id_for(scope_enum, owner_id),
            skill_id=skill_id,
            helped=body.helped,
        )
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.skills.outcome",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Skill #{skill_id} outcome helped={body.helped}",
    )
    await db.commit()
    return {"status": "recorded", "skill_id": skill_id, "helped": body.helped, "result": result}


@router.post("/skills/{skill_id}/retire")
async def retire_skill_route(
    skill_id: int,
    body: SkillMutationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scope_enum = MemoryScope(body.scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
            require_write=(scope_enum != MemoryScope.USER),
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    try:
        result = await svc.retire_scope_skill(scope=scope_enum, owner_id=owner_id, skill_id=skill_id)
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.skills.retired",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Retired skill #{skill_id}",
    )
    await db.commit()
    return {"status": "retired", "skill_id": skill_id, "result": result}


@router.post("/skills/{skill_id}/restore")
async def restore_skill_route(
    skill_id: int,
    body: SkillMutationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scope_enum = MemoryScope(body.scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
            require_write=(scope_enum != MemoryScope.USER),
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    try:
        result = await svc.restore_scope_skill(scope=scope_enum, owner_id=owner_id, skill_id=skill_id)
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.skills.restored",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Restored skill #{skill_id}",
    )
    await db.commit()
    return {"status": "restored", "skill_id": skill_id, "result": result}


@router.get("/timeline")
async def get_scope_timeline(
    scope: Literal["user", "workspace", "repository"] = Query(default="repository"),
    workspace_id: str | None = Query(default=None),
    repo_id: str | None = Query(default=None),
    intention_status: Literal["open", "done", "all"] = Query(default="open"),
    limit: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns structured Geniffy timeline state (now, episodes, lessons, open intentions)."""
    scope_enum = MemoryScope(scope)
    try:
        owner_id, _, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=workspace_id,
            repo_id=repo_id,
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    project = await _repo_project_name(db, r_id)
    try:
        snap = await svc.get_timeline_state(
            scope=scope_enum,
            owner_id=owner_id,
            project=project,
            limit=limit,
            intention_status=intention_status,
        )
        return snap.model_dump()
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc


@router.patch("/intentions/{intention_id}")
async def update_intention_route(
    intention_id: int,
    body: IntentionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    scope_enum = MemoryScope(body.scope)
    try:
        owner_id, ws_id, r_id, _ = await authorize_scope(
            db,
            user=current_user,
            scope=scope_enum,
            workspace_id=body.workspace_id,
            repo_id=body.repo_id,
            require_write=(scope_enum != MemoryScope.USER),
        )
    except Exception as exc:
        raise _translate_auth_error(exc) from exc

    svc = get_memory_service()
    try:
        result = await svc.update_intention_status(
            scope=scope_enum,
            owner_id=owner_id,
            intention_id=intention_id,
            status=body.status,
        )
    except OrionMemoryError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc)) from exc

    await record_memory_audit(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        operation="memory.intentions.updated",
        status="succeeded",
        user_id=current_user.id,
        workspace_id=ws_id,
        repo_id=r_id,
        detail=f"Intention #{intention_id} -> {body.status}",
    )
    await db.commit()
    return {"status": body.status, "intention_id": intention_id, "result": result}
