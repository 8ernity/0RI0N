"""Structured engineering summary and handoff builders for Geniffy ingestion."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from orion_memory.classification import classify_engineering_event, should_remember_event
from orion_memory.identifiers import (
    build_project_id,
    normalize_repository_name,
    normalize_repository_url,
)
from orion_memory.sanitization import sanitize_engineering_payload
from orion_memory.schemas import (
    AgentSource,
    EngineeringMemoryMetadata,
    IngestedMemoryPayload,
    MemoryEventType,
    MemoryScope,
    SanitizationResult,
    StructuredHandoffPayload,
    VerificationStatus,
    VisibilityScope,
)


def _coerce_agent_source(raw: AgentSource | str | None) -> AgentSource:
    if isinstance(raw, AgentSource):
        return raw
    try:
        return AgentSource(str(raw or "orion").strip().lower())
    except ValueError:
        return AgentSource.ORION


def build_ingested_payload(
    *,
    scope: MemoryScope | str,
    requested_event_type: MemoryEventType | str,
    source_ref: str,
    title: str,
    summary: str,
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
    agent_source: AgentSource | str | None = None,
    memory_type: str | None = None,
    task_id: str | None = None,
    related_memory_ids: list[str] | None = None,
    visibility_scope: VisibilityScope | str | None = None,
    created_at: str | None = None,
) -> tuple[IngestedMemoryPayload | None, str | None]:
    """Builds a classified `IngestedMemoryPayload` or returns `(None, skip_reason)`."""
    event_type, verification_status, confidence, importance = classify_engineering_event(
        requested_event_type=requested_event_type,
        scope=scope,
        title=title,
        summary=summary,
        evidence=evidence,
    )

    keep, skip_reason = should_remember_event(
        event_type=event_type,
        title=title,
        summary=summary,
        verification_status=verification_status,
    )
    if not keep:
        return None, skip_reason

    scope_enum = MemoryScope(scope)
    created_at_iso = created_at or datetime.now(UTC).isoformat()
    repo_name = normalize_repository_name(repository_name or repository) or (repository or "")
    repo_url = normalize_repository_url(repository_url or repository, repository_name=repo_name)
    effective_repo_id = repository_id
    effective_project_id = project_id or build_project_id(
        repository_id=effective_repo_id,
        repository_name=repo_name or repository,
    )
    agent_enum = _coerce_agent_source(agent_source)
    memory_type_value = (memory_type or event_type.value).strip()[:80]
    try:
        vis_enum = VisibilityScope(visibility_scope) if visibility_scope else {
            MemoryScope.USER: VisibilityScope.USER,
            MemoryScope.WORKSPACE: VisibilityScope.WORKSPACE,
            MemoryScope.REPOSITORY: VisibilityScope.REPOSITORY,
        }[scope_enum]
    except ValueError:
        vis_enum = VisibilityScope.REPOSITORY

    metadata = EngineeringMemoryMetadata(
        project_id=effective_project_id,
        repository_id=effective_repo_id,
        repository_name=repo_name or repository,
        repository_url=repo_url or None,
        branch=branch.strip() if isinstance(branch, str) and branch.strip() else None,
        commit_sha=commit_sha.strip()[:64] if commit_sha else None,
        agent_source=agent_enum,
        memory_type=memory_type_value,
        created_at=created_at_iso,
        task_id=task_id.strip()[:128] if task_id else None,
        session_id=session_id.strip()[:128] if session_id else None,
        confidence=confidence,
        verification_status=verification_status,
        related_memory_ids=[str(x) for x in (related_memory_ids or []) if str(x).strip()][:30],
        visibility_scope=vis_enum,
    )

    labels: dict[str, Any] = {
        "scope": scope_enum.value,
        "event_type": event_type.value,
        "verification": verification_status.value,
        "confidence": confidence,
        "importance": importance,
    }
    if repository or repo_name:
        labels["repo"] = repository or repo_name
    if commit_sha:
        labels["commit"] = commit_sha[:12]
    if session_id:
        labels["session_id"] = session_id[:48]
    # Unified provenance metadata mapped only to Geniffy-supported string labels.
    labels.update(metadata.to_labels())
    if extra_labels:
        labels.update(extra_labels)

    payload = IngestedMemoryPayload(
        scope=scope_enum,
        event_type=event_type,
        repository=repository or repo_name,
        title=title.strip()[:160],
        summary=summary.strip()[:1600],
        root_cause=root_cause.strip()[:800],
        resolution=resolution.strip()[:800],
        verification=verification.strip()[:600],
        files_changed=[f.strip() for f in (files_changed or []) if f and f.strip()][:20],
        failed_command=failed_command.strip()[:240],
        recommended_next_action=recommended_next_action.strip()[:400],
        commit_sha=commit_sha.strip() if commit_sha else None,
        session_id=session_id.strip() if session_id else None,
        source_ref=source_ref.strip(),
        confidence=confidence,
        verification_status=verification_status,
        importance=importance,
        timestamp=created_at_iso,
        labels={k: str(v) for k, v in labels.items() if v is not None},
        project_id=effective_project_id,
        repository_id=effective_repo_id,
        repository_name=repo_name or None,
        repository_url=repo_url or None,
        branch=metadata.branch,
        agent_source=agent_enum,
        memory_type=memory_type_value,
        created_at=created_at_iso,
        task_id=metadata.task_id,
        related_memory_ids=metadata.related_memory_ids,
        visibility_scope=vis_enum,
        metadata=metadata,
    )
    return payload, None


def render_memory_document(payload: IngestedMemoryPayload) -> SanitizationResult:
    """Formats a structured engineering summary and sanitizes it for Geniffy upload."""
    lines: list[str] = []
    if payload.repository:
        lines.append(f"Repository: {payload.repository}")
    if payload.repository_url:
        lines.append(f"Repository URL: {payload.repository_url}")
    if payload.project_id:
        lines.append(f"Project ID: {payload.project_id}")
    if payload.repository_id:
        lines.append(f"Repository ID: {payload.repository_id}")
    if payload.branch:
        lines.append(f"Branch: {payload.branch}")
    lines.append(f"Scope: {payload.scope.value}")
    lines.append(f"Event: {payload.event_type.value}")
    lines.append(f"Agent Source: {payload.agent_source.value}")
    lines.append(f"Visibility Scope: {payload.visibility_scope.value}")
    if payload.task_id:
        lines.append(f"Task ID: {payload.task_id}")
    if payload.session_id:
        lines.append(f"Session ID: {payload.session_id}")
    lines.append(f"Verification Status: {payload.verification_status.value}")
    if payload.commit_sha:
        lines.append(f"Commit: {payload.commit_sha}")
    if payload.related_memory_ids:
        lines.append(f"Related Memory IDs: {', '.join(payload.related_memory_ids)}")
    lines.append(f"Title: {payload.title}")
    lines.append("")
    lines.append(f"Summary:\n{payload.summary}")

    if payload.files_changed:
        lines.append("\nFiles Affected:\n" + ", ".join(payload.files_changed))

    if payload.root_cause:
        lines.append(f"\nRoot cause:\n{payload.root_cause}")

    if payload.failed_command:
        lines.append(f"\nFailed command:\n{payload.failed_command}")

    if payload.resolution:
        label = (
            "Attempted approach (FAILED — do not recommend as verified fix)"
            if payload.verification_status == VerificationStatus.FAILED
            else "Resolution"
        )
        lines.append(f"\n{label}:\n{payload.resolution}")

    if payload.recommended_next_action:
        lines.append(f"\nRecommended next action:\n{payload.recommended_next_action}")

    if payload.verification:
        lines.append(f"\nVerification evidence:\n{payload.verification}")

    lines.append(f"\nTimestamp: {payload.timestamp}")

    document = "\n".join(lines)
    return sanitize_engineering_payload(document, payload.labels)


def render_handoff_document(handoff: StructuredHandoffPayload) -> SanitizationResult:
    """Formats a structured handoff with the required 7 sections and provenance labels."""
    files_str = ", ".join(handoff.files_changed) if handoff.files_changed else "No file edits recorded."
    commit_str = handoff.commit_sha or "HEAD"
    repo_name = normalize_repository_name(handoff.repository) or handoff.repository
    repo_url = normalize_repository_url(handoff.repository_url or handoff.repository, repository_name=repo_name)
    repo_id = handoff.repository_id
    project_id = handoff.project_id or build_project_id(
        repository_id=repo_id, repository_name=repo_name
    )
    agent_source = _coerce_agent_source(handoff.source_agent)
    metadata = EngineeringMemoryMetadata(
        project_id=project_id,
        repository_id=repo_id,
        repository_name=repo_name,
        repository_url=repo_url or None,
        branch=handoff.branch,
        commit_sha=handoff.commit_sha,
        agent_source=agent_source,
        memory_type=MemoryEventType.SESSION_HANDOFF.value,
        task_id=handoff.task_id,
        session_id=handoff.session_id,
        confidence="high",
        verification_status=handoff.verification_status,
        visibility_scope=VisibilityScope.REPOSITORY,
    )

    doc = "\n".join(
        [
            f"# Session Handoff — {handoff.repository}",
            "",
            f"Source Agent: {agent_source.value}",
            f"Destination Agent: {handoff.destination_agent or 'all-agents'}",
            f"Project ID: {project_id}",
            f"Repository: {repo_name}",
            f"Repository URL: {repo_url}",
            f"Branch: {handoff.branch}",
            f"Commit SHA: {commit_str}",
            f"Files Changed: {files_str}",
            "",
            "### Context",
            handoff.context.strip(),
            "",
            "### Objective",
            handoff.objective.strip(),
            "",
            "### Completed",
            (handoff.completed or handoff.done).strip(),
            "",
            "### Decisions",
            (handoff.decisions or handoff.failed_approaches).strip(),
            "",
            "### Evidence",
            (handoff.evidence or handoff.verified_knowledge).strip(),
            "",
            "### Unresolved",
            (handoff.unresolved or handoff.broken).strip(),
            "",
            "### Next actions",
            (handoff.next_actions or handoff.next_steps).strip(),
            "",
            "### REPOSITORY STATE",
            f"Repository: {handoff.repository}",
            f"Branch: {handoff.branch}",
            f"Base Commit SHA: {commit_str}",
            f"Changed Files: {files_str}",
            "",
            "### Compatibility Fields",
            "### DONE",
            (handoff.completed or handoff.done).strip(),
            "",
            "### NEXT",
            (handoff.next_actions or handoff.next_steps).strip(),
            "",
            "### BROKEN",
            (handoff.unresolved or handoff.broken or "None reported.").strip(),
            "",
            "### FAILED APPROACHES",
            (handoff.decisions or handoff.failed_approaches or "None recorded in this session.").strip(),
            "",
            "### VERIFIED KNOWLEDGE",
            (handoff.verified_knowledge or handoff.evidence).strip(),
            "",
            "### EVIDENCE",
            (handoff.evidence or handoff.verified_knowledge).strip(),
        ]
    )
    labels: dict[str, Any] = {
        "scope": MemoryScope.REPOSITORY.value,
        "event_type": MemoryEventType.SESSION_HANDOFF.value,
        "repo": handoff.repository,
        "branch": handoff.branch,
        "verification": handoff.verification_status.value,
        "importance": "high",
    }
    if handoff.commit_sha:
        labels["commit"] = handoff.commit_sha[:12]
    if handoff.session_id:
        labels["session_id"] = handoff.session_id[:48]
    labels.update(metadata.to_labels())
    labels["source_agent"] = agent_source.value
    labels["destination_agent"] = handoff.destination_agent or "all-agents"
    return sanitize_engineering_payload(doc, labels, max_chars=5200)
