"""Structured engineering summary and handoff builders for Geniffy ingestion."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from orion_memory.classification import classify_engineering_event, should_remember_event
from orion_memory.sanitization import sanitize_engineering_payload
from orion_memory.schemas import (
    IngestedMemoryPayload,
    MemoryEventType,
    MemoryScope,
    SanitizationResult,
    StructuredHandoffPayload,
    VerificationStatus,
)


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
    labels: dict[str, Any] = {
        "scope": scope_enum.value,
        "event_type": event_type.value,
        "verification": verification_status.value,
        "confidence": confidence,
        "importance": importance,
    }
    if repository:
        labels["repo"] = repository
    if commit_sha:
        labels["commit"] = commit_sha[:12]
    if session_id:
        labels["session_id"] = session_id[:48]
    if extra_labels:
        labels.update(extra_labels)

    payload = IngestedMemoryPayload(
        scope=scope_enum,
        event_type=event_type,
        repository=repository,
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
        timestamp=datetime.now(UTC).isoformat(),
        labels={k: str(v) for k, v in labels.items() if v is not None},
    )
    return payload, None


def render_memory_document(payload: IngestedMemoryPayload) -> SanitizationResult:
    """Formats a structured engineering summary and sanitizes it for Geniffy upload."""
    lines: list[str] = []
    if payload.repository:
        lines.append(f"Repository: {payload.repository}")
    lines.append(f"Scope: {payload.scope.value}")
    lines.append(f"Event: {payload.event_type.value}")
    lines.append(f"Verification Status: {payload.verification_status.value}")
    if payload.commit_sha:
        lines.append(f"Commit: {payload.commit_sha}")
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
    """Formats a structured session handoff document with mandatory continuity sections."""
    files_str = ", ".join(handoff.files_changed) if handoff.files_changed else "No file edits recorded."
    commit_str = handoff.commit_sha or "HEAD"
    doc = "\n".join(
        [
            f"# Session Handoff — {handoff.repository}",
            "",
            "### DONE",
            handoff.done.strip(),
            "",
            "### NEXT",
            handoff.next_steps.strip(),
            "",
            "### BROKEN",
            handoff.broken.strip(),
            "",
            "### FAILED APPROACHES",
            handoff.failed_approaches.strip(),
            "",
            "### VERIFIED KNOWLEDGE",
            handoff.verified_knowledge.strip(),
            "",
            "### REPOSITORY STATE",
            f"Repository: {handoff.repository}",
            f"Branch: {handoff.branch}",
            f"Base Commit SHA: {commit_str}",
            f"Changed Files: {files_str}",
            "",
            "### EVIDENCE",
            handoff.evidence.strip(),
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
    return sanitize_engineering_payload(doc, labels, max_chars=4000)
