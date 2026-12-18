"""PostgreSQL-backed authorization, configuration, transactional sync, and audit store for Geniffy memory."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta
from typing import Any

from orion_api.config import Settings, get_settings
from orion_api.db.models import (
    MemoryConfiguration,
    MemoryOperationAudit,
    MemorySyncEvent,
    OutboxEvent,
    Repository,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.logging import redact_string, request_id_ctx
from orion_memory import (
    BuiltMemoryContext,
    GeniffyMemoryClient,
    MemoryApprovalPolicy,
    MemoryEventType,
    MemoryScope,
    MemoryService,
    OrionMemoryError,
    ProjectIdentity,
    StructuredHandoffPayload,
    VerificationStatus,
    build_idempotency_key,
    build_repository_identity,
    build_space_id,
)
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_MEMORY_CLIENT_CACHE: tuple[tuple[Any, ...], GeniffyMemoryClient] | None = None
_ADMIN_ROLES = frozenset({"owner", "admin"})


def get_memory_client(settings: Settings | None = None) -> GeniffyMemoryClient:
    """Returns a cached GeniffyMemoryClient bound to the current backend configuration."""
    global _MEMORY_CLIENT_CACHE
    cfg = settings or get_settings()
    sig = (
        bool(cfg.geniffy_enabled),
        cfg.geniffy_api_key or "",
        cfg.geniffy_environment,
        cfg.geniffy_base_url or "",
        float(cfg.geniffy_request_timeout_seconds),
        int(cfg.geniffy_max_retries),
    )
    if _MEMORY_CLIENT_CACHE is not None and _MEMORY_CLIENT_CACHE[0] == sig:
        return _MEMORY_CLIENT_CACHE[1]
    client = GeniffyMemoryClient(
        enabled=cfg.geniffy_enabled,
        api_key=cfg.geniffy_api_key,
        environment=cfg.geniffy_environment,
        base_url=cfg.geniffy_base_url,
        timeout_seconds=cfg.geniffy_request_timeout_seconds,
        max_retries=min(3, cfg.geniffy_max_retries),
    )
    _MEMORY_CLIENT_CACHE = (sig, client)
    return client


def get_memory_service(
    settings: Settings | None = None,
    *,
    client: GeniffyMemoryClient | None = None,
) -> MemoryService:
    return MemoryService(client or get_memory_client(settings))


async def authorize_scope(
    db: AsyncSession,
    *,
    user: User,
    scope: MemoryScope,
    workspace_id: str | None = None,
    repo_id: str | None = None,
    require_write: bool = False,
) -> tuple[str, str | None, str | None, str | None]:
    """Verifies current PostgreSQL membership/ownership for a memory scope.

    Returns `(owner_id, resolved_workspace_id, resolved_repo_id, repo_full_name)`.
    Raises `PermissionError` or `LookupError` on unauthorized or missing resources.
    """
    if scope == MemoryScope.USER:
        return user.id, workspace_id, None, None

    if scope == MemoryScope.WORKSPACE:
        ws_id = workspace_id
        if not ws_id:
            stmt = select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == user.id).limit(1)
            ws_id = (await db.execute(stmt)).scalar_one_or_none()
        if not ws_id:
            raise PermissionError("No authorized workspace membership found.")
        member = (
            await db.execute(
                select(WorkspaceMember, Workspace)
                .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                .where(
                    WorkspaceMember.workspace_id == ws_id,
                    WorkspaceMember.user_id == user.id,
                    Workspace.disabled_at.is_(None),
                )
            )
        ).first()
        if member is None:
            raise PermissionError("Workspace access denied or workspace disabled.")
        wm = member[0]
        if require_write and wm.role not in _ADMIN_ROLES:
            raise PermissionError("Workspace admin or owner role required to modify or delete workspace memory.")
        return ws_id, ws_id, None, None

    # MemoryScope.REPOSITORY
    if not repo_id:
        raise ValueError("repo_id is required for repository memory scope.")
    repo = (
        await db.execute(
            select(Repository).where(Repository.id == repo_id)
        )
    ).scalar_one_or_none()
    if repo is None:
        raise LookupError("Repository not found.")
    if workspace_id and repo.workspace_id != workspace_id:
        raise PermissionError("Repository does not belong to the active workspace.")
    member = (
        await db.execute(
            select(WorkspaceMember, Workspace)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .where(
                WorkspaceMember.workspace_id == repo.workspace_id,
                WorkspaceMember.user_id == user.id,
                Workspace.disabled_at.is_(None),
            )
        )
    ).first()
    if member is None:
        raise PermissionError("Repository memory access denied.")
    wm = member[0]
    if require_write and wm.role not in _ADMIN_ROLES:
        raise PermissionError("Workspace admin or owner role required to modify or delete repository memory.")
    return repo.id, repo.workspace_id, repo.id, repo.full_name


async def _apply_repository_identity(
    db: AsyncSession,
    row: MemoryConfiguration,
    *,
    repository_id: str,
    environment: str,
) -> ProjectIdentity | None:
    repo = await db.get(Repository, repository_id)
    if repo is None:
        return None
    identity = build_repository_identity(
        orion_repository_id=repo.id,
        repository_name=repo.full_name,
        github_repository_id=repo.github_repo_id,
        environment=environment,
        geniffy_space_id=row.space_id,
    )
    existing = dict(row.config_json or {})
    existing["project_identity"] = identity.model_dump()
    existing["geniffy_space_id"] = row.space_id
    existing["identity_source"] = "server_canonical"
    row.config_json = existing
    return identity


async def ensure_memory_config(
    db: AsyncSession,
    *,
    scope: MemoryScope,
    owner_id: str,
    workspace_id: str | None = None,
    repo_id: str | None = None,
    environment: str | None = None,
) -> MemoryConfiguration:
    """Returns or initializes a PostgreSQL MemoryConfiguration with server-generated space_id."""
    cfg_stmt = select(MemoryConfiguration).where(
        MemoryConfiguration.scope == scope.value,
        MemoryConfiguration.owner_id == owner_id,
    )
    row = (await db.execute(cfg_stmt)).scalar_one_or_none()
    env = environment or get_settings().geniffy_environment
    expected_space = build_space_id(scope, owner_id, environment=env)
    if row is not None:
        if not row.space_id:
            row.space_id = expected_space
        if scope == MemoryScope.REPOSITORY:
            await _apply_repository_identity(
                db, row, repository_id=repo_id or owner_id, environment=env
            )
        return row

    row = MemoryConfiguration(
        scope=scope.value,
        owner_id=owner_id,
        workspace_id=workspace_id,
        repo_id=repo_id,
        enabled=True,
        space_id=expected_space,
        auto_retrieve=True,
        auto_save=True,
        approval_policy=MemoryApprovalPolicy.AUTO_VERIFIED_ONLY.value,
        retention_days=180 if scope == MemoryScope.REPOSITORY else 365,
        config_json={},
    )
    db.add(row)
    await db.flush()
    if scope == MemoryScope.REPOSITORY:
        await _apply_repository_identity(
            db, row, repository_id=repo_id or owner_id, environment=env
        )
    return row


async def record_memory_audit(
    db: AsyncSession,
    *,
    scope: MemoryScope | str,
    owner_id: str,
    operation: str,
    status: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    repo_id: str | None = None,
    detail: str | None = None,
    correlation_id: str | None = None,
) -> MemoryOperationAudit:
    audit = MemoryOperationAudit(
        user_id=user_id,
        workspace_id=workspace_id,
        repo_id=repo_id,
        scope=MemoryScope(scope).value,
        owner_id=owner_id,
        operation=operation[:64],
        status=status[:32],
        detail=redact_string(detail)[:500] if detail else None,
        correlation_id=correlation_id or request_id_ctx.get(),
    )
    db.add(audit)
    await db.flush()
    return audit


async def retrieve_authorized_context(
    db: AsyncSession,
    *,
    task_query: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    repo_id: str | None = None,
    memory_service: MemoryService | None = None,
) -> BuiltMemoryContext:
    """Checks current DB membership + per-scope settings, then retrieves bounded historical context."""
    svc = memory_service or get_memory_service()
    if not svc.client.enabled or (not svc.client.is_configured and svc.client._client_factory is None):
        return BuiltMemoryContext(enabled=False)

    include_user = False
    include_workspace = False
    include_repo = False
    repo_full_name: str | None = None

    if user_id:
        user_row = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user_row is not None:
            ucfg = await ensure_memory_config(db, scope=MemoryScope.USER, owner_id=user_id)
            include_user = bool(ucfg.enabled and ucfg.auto_retrieve and not ucfg.deletion_pending)

    if workspace_id:
        ws_ok = False
        if user_id:
            ws_ok = (
                await db.execute(
                    select(WorkspaceMember.id)
                    .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                    .where(
                        WorkspaceMember.workspace_id == workspace_id,
                        WorkspaceMember.user_id == user_id,
                        Workspace.disabled_at.is_(None),
                    )
                )
            ).scalar_one_or_none() is not None
        else:
            ws_ok = (
                await db.execute(
                    select(Workspace.id).where(Workspace.id == workspace_id, Workspace.disabled_at.is_(None))
                )
            ).scalar_one_or_none() is not None
        if ws_ok:
            wcfg = await ensure_memory_config(
                db, scope=MemoryScope.WORKSPACE, owner_id=workspace_id, workspace_id=workspace_id
            )
            include_workspace = bool(wcfg.enabled and wcfg.auto_retrieve and not wcfg.deletion_pending)

    if repo_id:
        repo_row = (await db.execute(select(Repository).where(Repository.id == repo_id))).scalar_one_or_none()
        if repo_row is not None:
            repo_full_name = repo_row.full_name
            member_ok = True
            if user_id:
                member_ok = (
                    await db.execute(
                        select(WorkspaceMember.id)
                        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
                        .where(
                            WorkspaceMember.workspace_id == repo_row.workspace_id,
                            WorkspaceMember.user_id == user_id,
                            Workspace.disabled_at.is_(None),
                        )
                    )
                ).scalar_one_or_none() is not None
            if member_ok:
                rcfg = await ensure_memory_config(
                    db,
                    scope=MemoryScope.REPOSITORY,
                    owner_id=repo_id,
                    workspace_id=repo_row.workspace_id,
                    repo_id=repo_id,
                )
                include_repo = bool(rcfg.enabled and rcfg.auto_retrieve and not rcfg.deletion_pending)

    ctx = await svc.retrieve_agent_context(
        task_query=task_query,
        user_id=user_id if include_user else None,
        workspace_id=workspace_id if include_workspace else None,
        repo_id=repo_id if include_repo else None,
        repo_full_name=repo_full_name,
        include_user=include_user,
        include_workspace=include_workspace,
        include_repository=include_repo,
    )

    now = datetime.utcnow()
    for sc in ctx.scopes_queried:
        oid = repo_id if sc == MemoryScope.REPOSITORY else (workspace_id if sc == MemoryScope.WORKSPACE else user_id)
        if sc in ctx.scopes_degraded:
            if oid:
                await record_memory_audit(
                    db,
                    scope=sc,
                    owner_id=oid,
                    operation="memory.retrieval.degraded",
                    status="degraded",
                    user_id=user_id,
                    workspace_id=workspace_id,
                    repo_id=repo_id,
                    detail=ctx.degraded_reason or "Geniffy unavailable during context retrieval.",
                )
            continue
        if oid:
            cfg_row = (
                await db.execute(
                    select(MemoryConfiguration).where(
                        MemoryConfiguration.scope == sc.value,
                        MemoryConfiguration.owner_id == oid,
                    )
                )
            ).scalar_one_or_none()
            if cfg_row is not None:
                cfg_row.last_retrieval_at = now
    if ctx.briefing_present or ctx.memory_count > 0:
        audit_scope = MemoryScope.REPOSITORY if repo_id else (MemoryScope.WORKSPACE if workspace_id else MemoryScope.USER)
        audit_owner = repo_id or workspace_id or (user_id or "system")
        await record_memory_audit(
            db,
            scope=audit_scope,
            owner_id=audit_owner,
            operation="memory.briefing.retrieved" if ctx.briefing_present else "memory.context.retrieved",
            status="succeeded",
            user_id=user_id,
            workspace_id=workspace_id,
            repo_id=repo_id,
            detail=f"Retrieved {ctx.memory_count} historical memories (briefing={ctx.briefing_present})",
        )
    await db.flush()
    return ctx


async def enqueue_memory_sync_event(
    db: AsyncSession,
    *,
    scope: MemoryScope | str,
    owner_id: str,
    requested_event_type: MemoryEventType | str,
    source_ref: str,
    title: str,
    summary: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    repo_id: str | None = None,
    repository: str | None = None,
    root_cause: str = "",
    resolution: str = "",
    verification: str = "",
    files_changed: list[str] | None = None,
    failed_command: str = "",
    recommended_next_action: str = "",
    commit_sha: str | None = None,
    session_id: str | None = None,
    evidence: dict[str, Any] | None = None,
    extra_labels: dict[str, Any] | None = None,
    project_id: str | None = None,
    repository_id: str | None = None,
    repository_name: str | None = None,
    repository_url: str | None = None,
    branch: str | None = None,
    agent_source: str | None = None,
    memory_type: str | None = None,
    task_id: str | None = None,
    related_memory_ids: list[str] | None = None,
    visibility_scope: str | None = None,
    created_at: str | None = None,
    correlation_id: str | None = None,
    memory_service: MemoryService | None = None,
) -> MemorySyncEvent | None:
    """Sanitizes, classifies, and transactionally enqueues a MemorySyncEvent + OutboxEvent.

    Never fails callers when Geniffy is disabled; still respects per-scope settings.
    """
    scope_enum = MemoryScope(scope)
    svc = memory_service or get_memory_service()
    cfg = await ensure_memory_config(
        db,
        scope=scope_enum,
        owner_id=owner_id,
        workspace_id=workspace_id,
        repo_id=repo_id,
    )
    if not cfg.enabled or not cfg.auto_save or cfg.deletion_pending:
        return None

    # Resolve canonical repository identity/provenance from PostgreSQL (never client-supplied).
    effective_repo_id = repository_id or (owner_id if scope_enum == MemoryScope.REPOSITORY else None)
    effective_project_id = project_id
    effective_repo_name = repository_name or repository
    effective_repo_url = repository_url
    if scope_enum == MemoryScope.REPOSITORY and effective_repo_id:
        repo_row = await db.get(Repository, effective_repo_id)
        if repo_row is not None:
            identity = build_repository_identity(
                orion_repository_id=repo_row.id,
                repository_name=repo_row.full_name,
                github_repository_id=repo_row.github_repo_id,
                environment=svc.client.environment,
                geniffy_space_id=cfg.space_id,
            )
            effective_project_id = effective_project_id or identity.project_id
            effective_repo_name = effective_repo_name or identity.repository_name
            effective_repo_url = effective_repo_url or identity.repository_url
            effective_repo_id = effective_repo_id or identity.repository_id

    payload, sanitized, skip_reason = svc.prepare_ingestion(
        scope=scope_enum,
        owner_id=owner_id,
        requested_event_type=requested_event_type,
        source_ref=source_ref,
        title=title,
        summary=summary,
        repository=repository or effective_repo_name,
        root_cause=root_cause,
        resolution=resolution,
        verification=verification,
        files_changed=files_changed,
        failed_command=failed_command,
        recommended_next_action=recommended_next_action,
        commit_sha=commit_sha,
        session_id=session_id,
        evidence=evidence,
        extra_labels=extra_labels,
        project_id=effective_project_id,
        repository_id=effective_repo_id,
        repository_name=effective_repo_name,
        repository_url=effective_repo_url,
        branch=branch,
        agent_source=agent_source,
        memory_type=memory_type,
        task_id=task_id,
        related_memory_ids=related_memory_ids,
        visibility_scope=visibility_scope,
        created_at=created_at,
    )
    if payload is None or sanitized is None:
        logger.debug("Skipping memory event (%s): %s", requested_event_type, skip_reason)
        return None

    # Enforce approval policy (manual approval waits in PENDING_APPROVAL if configured,
    # auto_verified_only rejects unverified repairs unless failed outcome lesson).
    initial_status = "PENDING"
    if cfg.approval_policy == MemoryApprovalPolicy.MANUAL_APPROVAL.value:
        initial_status = "AWAITING_APPROVAL"
    elif (
        cfg.approval_policy == MemoryApprovalPolicy.AUTO_VERIFIED_ONLY.value
        and payload.event_type == MemoryEventType.REPAIR_VERIFIED
        and payload.verification_status != VerificationStatus.VERIFIED
    ):
        logger.debug("Skipping unverified repair due to AUTO_VERIFIED_ONLY policy.")
        return None

    content_basis = "\n".join(
        [
            payload.title,
            payload.summary,
            payload.root_cause,
            payload.resolution,
            payload.verification,
        ]
    )
    content_hash = hashlib.sha256(content_basis.encode("utf-8")).hexdigest()[:16]
    idem_key = build_idempotency_key(
        scope_enum,
        owner_id,
        payload.event_type.value,
        payload.source_ref,
        content_hash,
    )
    existing = (
        await db.execute(select(MemorySyncEvent).where(MemorySyncEvent.idempotency_key == idem_key))
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    event_row = MemorySyncEvent(
        scope=scope_enum.value,
        owner_id=owner_id,
        user_id=user_id,
        workspace_id=workspace_id,
        repo_id=repo_id,
        space_id=cfg.space_id,
        event_type=payload.event_type.value,
        source_ref=payload.source_ref[:128],
        title=payload.title[:160],
        sanitized_text=sanitized.text,
        labels_json=sanitized.metadata,
        idempotency_key=idem_key,
        status=initial_status,
        attempt_count=0,
        next_retry_at=datetime.utcnow(),
        correlation_id=correlation_id or request_id_ctx.get(),
    )
    db.add(event_row)
    await db.flush()

    if initial_status == "PENDING" and svc.client.enabled:
        db.add(
            OutboxEvent(
                aggregate_type="memory_sync_event",
                aggregate_id=event_row.id,
                event_type="memory.sync",
                payload_json={"memory_sync_event_id": event_row.id, "scope": scope_enum.value},
                status="PENDING",
                available_at=datetime.utcnow(),
            )
        )
        await db.flush()

    return event_row


async def enqueue_session_handoff_event(
    db: AsyncSession,
    *,
    repo_id: str,
    repository: str,
    handoff: StructuredHandoffPayload,
    user_id: str | None = None,
    workspace_id: str | None = None,
    source_ref: str | None = None,
    correlation_id: str | None = None,
    memory_service: MemoryService | None = None,
) -> MemorySyncEvent | None:
    """Sanitizes and queues a structured engineering session handoff for Geniffy."""
    svc = memory_service or get_memory_service()
    cfg = await ensure_memory_config(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        workspace_id=workspace_id,
        repo_id=repo_id,
    )
    if not cfg.enabled or cfg.deletion_pending:
        return None

    if not handoff.project_id or not handoff.repository_id or not handoff.repository_url:
        repo_row = await db.get(Repository, repo_id)
        if repo_row is not None:
            identity = build_repository_identity(
                orion_repository_id=repo_row.id,
                repository_name=repo_row.full_name,
                github_repository_id=repo_row.github_repo_id,
                environment=svc.client.environment,
                geniffy_space_id=cfg.space_id,
            )
            handoff = handoff.model_copy(
                update={
                    "project_id": handoff.project_id or identity.project_id,
                    "repository_id": handoff.repository_id or identity.repository_id,
                    "repository_url": handoff.repository_url or identity.repository_url,
                }
            )

    sanitized = svc.prepare_handoff(handoff=handoff)
    if sanitized.blocked:
        return None

    ref = (source_ref or f"handoff:{handoff.session_id or repo_id}:{handoff.commit_sha or 'head'}")[:128]
    content_hash = hashlib.sha256(sanitized.text.encode("utf-8")).hexdigest()[:16]
    idem_key = build_idempotency_key(
        MemoryScope.REPOSITORY,
        repo_id,
        MemoryEventType.SESSION_HANDOFF.value,
        ref,
        content_hash,
    )
    existing = (
        await db.execute(select(MemorySyncEvent).where(MemorySyncEvent.idempotency_key == idem_key))
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    event_row = MemorySyncEvent(
        scope=MemoryScope.REPOSITORY.value,
        owner_id=repo_id,
        user_id=user_id,
        workspace_id=workspace_id,
        repo_id=repo_id,
        space_id=cfg.space_id,
        event_type=MemoryEventType.SESSION_HANDOFF.value,
        source_ref=ref,
        title=f"Session Handoff — {repository}"[:160],
        sanitized_text=sanitized.text,
        labels_json=sanitized.metadata,
        idempotency_key=idem_key,
        status="PENDING",
        attempt_count=0,
        next_retry_at=datetime.utcnow(),
        correlation_id=correlation_id or request_id_ctx.get(),
    )
    db.add(event_row)
    await db.flush()

    if svc.client.enabled:
        db.add(
            OutboxEvent(
                aggregate_type="memory_sync_event",
                aggregate_id=event_row.id,
                event_type="memory.sync",
                payload_json={"memory_sync_event_id": event_row.id, "scope": MemoryScope.REPOSITORY.value},
                status="PENDING",
                available_at=datetime.utcnow(),
            )
        )
        await db.flush()

    await record_memory_audit(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        operation="memory.handoff.queued",
        status="queued",
        user_id=user_id,
        workspace_id=workspace_id,
        repo_id=repo_id,
        detail=f"Queued structured session handoff for {repository}",
        correlation_id=correlation_id,
    )
    return event_row


async def process_pending_memory_sync_events(
    db: AsyncSession,
    *,
    limit: int = 25,
    event_id: str | None = None,
    event_ids: list[str] | None = None,
    memory_service: MemoryService | None = None,
    max_attempts: int | None = None,
    wait_for_indexing: bool = False,
    wait_timeout_seconds: float = 30.0,
    stale_processing_seconds: float = 900.0,
) -> dict[str, int]:
    """Dispatches due PENDING/FAILED and interrupted PROCESSING records to Geniffy."""
    settings = get_settings()
    svc = memory_service or get_memory_service(settings)
    if not svc.client.enabled:
        return {"processed": 0, "synced": 0, "failed": 0, "dead_letter": 0, "skipped_disabled": 1}

    cap_attempts = max(1, max_attempts if max_attempts is not None else settings.geniffy_max_retries)
    now = datetime.utcnow()
    stale_cutoff = now - timedelta(seconds=max(60.0, float(stale_processing_seconds)))
    stmt = select(MemorySyncEvent)
    if event_ids:
        stmt = stmt.where(MemorySyncEvent.id.in_(event_ids))
    elif event_id:
        stmt = stmt.where(MemorySyncEvent.id == event_id)
    else:
        stmt = stmt.where(
            or_(
                MemorySyncEvent.status == "PENDING",
                and_(MemorySyncEvent.status == "FAILED", MemorySyncEvent.next_retry_at <= now),
                and_(
                    MemorySyncEvent.status == "PROCESSING",
                    or_(
                        MemorySyncEvent.last_attempted_at.is_(None),
                        MemorySyncEvent.last_attempted_at <= stale_cutoff,
                    ),
                ),
            )
        )
    stmt = stmt.order_by(MemorySyncEvent.created_at.asc()).limit(limit)
    rows: list[MemorySyncEvent] = list((await db.execute(stmt)).scalars().all())

    summary = {"processed": 0, "synced": 0, "failed": 0, "dead_letter": 0, "skipped": 0}
    for row in rows:
        # Explicit dispatch must never re-send an already synced event or bypass a
        # human approval gate by treating AWAITING_APPROVAL as retryable.
        if row.status not in ("PENDING", "FAILED", "PROCESSING"):
            summary["skipped"] += 1
            continue
        if (
            row.status == "PROCESSING"
            and event_id is None
            and row.last_attempted_at is not None
            and row.last_attempted_at > stale_cutoff
        ):
            continue
        summary["processed"] += 1
        row.status = "PROCESSING"
        row.attempt_count += 1
        row.last_attempted_at = datetime.utcnow()
        await db.flush()

        try:
            res = await svc.sync_prepared_memory(
                scope=row.scope,
                owner_id=row.owner_id,
                event_type=row.event_type,
                source_ref=row.source_ref,
                title=row.title,
                sanitized_text=row.sanitized_text,
                labels=dict(row.labels_json or {}),
                said_at=row.created_at.isoformat() if row.created_at else None,
                session=(row.labels_json or {}).get("session_id"),
                wait_for_indexing=wait_for_indexing,
                wait_timeout_seconds=wait_timeout_seconds,
            )
            row.status = "SYNCED"
            row.external_source_id = res.get("source_id")
            row.last_error = None
            row.synced_at = datetime.utcnow()

            cfg_row = (
                await db.execute(
                    select(MemoryConfiguration).where(
                        MemoryConfiguration.scope == row.scope,
                        MemoryConfiguration.owner_id == row.owner_id,
                    )
                )
            ).scalar_one_or_none()
            if cfg_row is not None:
                cfg_row.last_synced_at = row.synced_at

            await record_memory_audit(
                db,
                scope=row.scope,
                owner_id=row.owner_id,
                operation="memory.sync",
                status="succeeded",
                user_id=row.user_id,
                workspace_id=row.workspace_id,
                repo_id=row.repo_id,
                detail=f"Synced event {row.event_type} ({row.source_ref})",
                correlation_id=row.correlation_id,
            )
            summary["synced"] += 1
        except (OrionMemoryError, Exception) as exc:
            err_msg = redact_string(str(exc))[:500]
            retryable = getattr(exc, "retryable", True)
            if not retryable or row.attempt_count >= cap_attempts:
                row.status = "DEAD_LETTER"
                summary["dead_letter"] += 1
            else:
                backoff_seconds = min(3600, 30 * (2 ** max(0, row.attempt_count - 1)))
                row.status = "FAILED"
                row.next_retry_at = datetime.utcnow() + timedelta(seconds=backoff_seconds)
                summary["failed"] += 1
            row.last_error = err_msg
            await record_memory_audit(
                db,
                scope=row.scope,
                owner_id=row.owner_id,
                operation="memory.sync",
                status="failed" if row.status == "FAILED" else "dead_letter",
                user_id=row.user_id,
                workspace_id=row.workspace_id,
                repo_id=row.repo_id,
                detail=err_msg,
                correlation_id=row.correlation_id,
            )
        await db.flush()

    return summary


async def delete_scope_space(
    db: AsyncSession,
    *,
    scope: MemoryScope,
    owner_id: str,
    user_id: str | None = None,
    workspace_id: str | None = None,
    repo_id: str | None = None,
    memory_service: MemoryService | None = None,
) -> tuple[bool, str | None]:
    """Deletes an entire Geniffy memory space cleanly, preserving retryable pending state on failure.

    Never claims external deletion succeeded unless confirmed by Geniffy or Geniffy is disabled/unconfigured.
    """
    svc = memory_service or get_memory_service()
    cfg = await ensure_memory_config(
        db,
        scope=scope,
        owner_id=owner_id,
        workspace_id=workspace_id,
        repo_id=repo_id,
    )
    cfg.deletion_pending = True
    cfg.deletion_error = None
    await db.flush()

    if not svc.client.enabled or (not svc.client.is_configured and svc.client._client_factory is None):
        # Local ORION metadata can be cleaned immediately when external Geniffy sync is disabled.
        await record_memory_audit(
            db,
            scope=scope,
            owner_id=owner_id,
            operation="memory.space.delete",
            status="skipped_disabled",
            user_id=user_id,
            workspace_id=workspace_id,
            repo_id=repo_id,
            detail="Geniffy disabled; cleared local configuration state.",
        )
        cfg.deletion_pending = False
        return True, None

    try:
        await svc.forget_scope(scope=scope, owner_id=owner_id)
        cfg.deletion_pending = False
        cfg.deletion_error = None
        await record_memory_audit(
            db,
            scope=scope,
            owner_id=owner_id,
            operation="memory.space.delete",
            status="succeeded",
            user_id=user_id,
            workspace_id=workspace_id,
            repo_id=repo_id,
            detail=f"Deleted Geniffy space {cfg.space_id}.",
        )
        return True, None
    except Exception as exc:
        err = redact_string(str(exc))[:500]
        cfg.deletion_pending = True
        cfg.deletion_error = err
        await record_memory_audit(
            db,
            scope=scope,
            owner_id=owner_id,
            operation="memory.space.delete",
            status="failed",
            user_id=user_id,
            workspace_id=workspace_id,
            repo_id=repo_id,
            detail=err,
        )
        return False, err


async def summarize_sync_counts(
    db: AsyncSession,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    repo_id: str | None = None,
) -> dict[str, int]:
    """Counts pending, failed, dead-letter, and synced events scoped strictly to authorized IDs."""
    filters = []
    if user_id:
        filters.append(and_(MemorySyncEvent.scope == MemoryScope.USER.value, MemorySyncEvent.owner_id == user_id))
    if workspace_id:
        filters.append(
            and_(MemorySyncEvent.scope == MemoryScope.WORKSPACE.value, MemorySyncEvent.owner_id == workspace_id)
        )
    if repo_id:
        filters.append(
            and_(MemorySyncEvent.scope == MemoryScope.REPOSITORY.value, MemorySyncEvent.owner_id == repo_id)
        )
    if not filters:
        return {"pending": 0, "failed": 0, "dead_letter": 0, "synced": 0, "awaiting_approval": 0}

    rows = (
        await db.execute(
            select(MemorySyncEvent.status, func.count(MemorySyncEvent.id))
            .where(or_(*filters))
            .group_by(MemorySyncEvent.status)
        )
    ).all()
    by_status = {str(status): int(count) for status, count in rows}
    return {
        "pending": by_status.get("PENDING", 0) + by_status.get("PROCESSING", 0),
        "failed": by_status.get("FAILED", 0),
        "dead_letter": by_status.get("DEAD_LETTER", 0),
        "synced": by_status.get("SYNCED", 0),
        "awaiting_approval": by_status.get("AWAITING_APPROVAL", 0),
    }


async def match_authorized_repair_skills(
    db: AsyncSession,
    *,
    repo_id: str,
    error: str,
    command: str | None = None,
    user_id: str | None = None,
    limit: int = 3,
    memory_service: MemoryService | None = None,
) -> list[dict[str, Any]]:
    """Fail-open skill matching inside an authorized repository's Geniffy space."""
    repo_row = (await db.execute(select(Repository).where(Repository.id == repo_id))).scalar_one_or_none()
    if repo_row is None:
        return []
    rcfg = await ensure_memory_config(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        workspace_id=repo_row.workspace_id,
        repo_id=repo_id,
    )
    if not rcfg.enabled or not rcfg.auto_retrieve or rcfg.deletion_pending:
        return []

    svc = memory_service or get_memory_service()
    skills = await svc.match_repair_skills(
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        error=error,
        command=command,
        project=repo_row.full_name,
        limit=limit,
    )
    if skills:
        await record_memory_audit(
            db,
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            operation="memory.skills.matched",
            status="succeeded",
            user_id=user_id,
            workspace_id=repo_row.workspace_id,
            repo_id=repo_id,
            detail=f"Matched {len(skills)} repair skill(s) for {repo_row.full_name}",
        )
        await db.flush()
    return [skill.model_dump() for skill in skills]


async def record_authorized_skill_outcome(
    db: AsyncSession,
    *,
    repo_id: str,
    skill_id: int,
    helped: bool,
    user_id: str | None = None,
    workspace_id: str | None = None,
    memory_service: MemoryService | None = None,
) -> dict[str, Any] | None:
    """Fail-open attribution of whether a matched skill helped resolve a verified check."""
    repo_row = (await db.execute(select(Repository).where(Repository.id == repo_id))).scalar_one_or_none()
    ws_id = workspace_id or (repo_row.workspace_id if repo_row else None)
    rcfg = await ensure_memory_config(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        workspace_id=ws_id,
        repo_id=repo_id,
    )
    if not rcfg.enabled or rcfg.deletion_pending:
        return None
    svc = memory_service or get_memory_service()
    out = await svc.report_skill_outcome(
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        skill_id=int(skill_id),
        helped=bool(helped),
    )
    if out is not None:
        await record_memory_audit(
            db,
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            operation="memory.skills.outcome",
            status="succeeded",
            user_id=user_id,
            workspace_id=ws_id,
            repo_id=repo_id,
            detail=f"Reported outcome helped={bool(helped)} for skill #{skill_id}",
        )
        await db.flush()
    return out


async def resolve_authorized_intentions(
    db: AsyncSession,
    *,
    repo_id: str,
    keywords: list[str],
    user_id: str | None = None,
    workspace_id: str | None = None,
    memory_service: MemoryService | None = None,
) -> list[int]:
    """Fail-open closing of open Geniffy intentions matched by a verified repair."""
    repo_row = (await db.execute(select(Repository).where(Repository.id == repo_id))).scalar_one_or_none()
    ws_id = workspace_id or (repo_row.workspace_id if repo_row else None)
    rcfg = await ensure_memory_config(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        workspace_id=ws_id,
        repo_id=repo_id,
    )
    if not rcfg.enabled or not rcfg.auto_save or rcfg.deletion_pending:
        return []
    svc = memory_service or get_memory_service()
    closed = await svc.resolve_matching_intentions(
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        keywords=keywords,
    )
    if closed:
        await record_memory_audit(
            db,
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            operation="memory.intentions.resolved",
            status="succeeded",
            user_id=user_id,
            workspace_id=ws_id,
            repo_id=repo_id,
            detail=f"Auto-completed intention(s): {', '.join(str(i) for i in closed)}",
        )
        await db.flush()
    return closed
