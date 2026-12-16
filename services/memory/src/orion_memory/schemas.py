"""Typed domain schemas for ORION persistent engineering memory."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class MemoryScope(StrEnum):
    USER = "user"
    WORKSPACE = "workspace"
    REPOSITORY = "repository"


class MemoryEventType(StrEnum):
    TASK_COMPLETED = "task.completed"
    INVESTIGATION_COMPLETED = "investigation.completed"
    REPAIR_VERIFIED = "repair.verified"
    REPAIR_FAILED = "repair.failed"
    ARCHITECTURE_DECISION = "architecture.decision"
    CI_FAILURE_RESOLVED = "ci.failure.resolved"
    PULL_REQUEST_MERGED = "pull_request.merged"
    SECURITY_FINDING_RESOLVED = "security.finding.resolved"
    SESSION_HANDOFF = "session.handoff"
    USER_PREFERENCE_UPDATED = "user.preference.updated"
    WORKSPACE_STANDARD_UPDATED = "workspace.standard.updated"


class VerificationStatus(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    FAILED = "failed"
    HISTORICAL = "historical"


class MemoryApprovalPolicy(StrEnum):
    AUTO_VERIFIED_ONLY = "auto_verified_only"
    AUTO_ALL_SANITIZED = "auto_all_sanitized"
    MANUAL_APPROVAL = "manual_approval"


class MemoryRecord(BaseModel):
    """Normalized representation of a stored Geniffy memory item."""

    id: int
    scope: MemoryScope
    space_id: str
    text: str
    kind: str = "detail"
    about: str | None = None
    status: str = "current"
    learned_at: str | None = None
    said_at: str | None = None
    source_id: str | None = None
    source_title: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)


class MemoryDetailRecord(BaseModel):
    """Full source-backed memory detail retrieved via Geniffy memories.get()."""

    memory: MemoryRecord
    quote: str | None = None
    history: list[MemoryRecord] = Field(default_factory=list)


class ProjectMemoryHighlights(BaseModel):
    """Real Geniffy-backed project memory digest (no fabricated counts)."""

    total_memories: int = 0
    latest_handoff: MemoryRecord | None = None
    latest_verified_fix: MemoryRecord | None = None
    outstanding_failed_attempts: list[MemoryRecord] = Field(default_factory=list)
    recent_memories: list[MemoryRecord] = Field(default_factory=list)


class MemorySearchResult(BaseModel):
    """Result returned by inspection or semantic search over an authorized scope."""

    scope: MemoryScope
    space_id: str
    query: str = ""
    memories: list[MemoryRecord] = Field(default_factory=list)
    briefing: str = ""
    total: int = 0
    next_cursor: int | None = None
    highlights: ProjectMemoryHighlights | None = None


class RetrievedScopeContext(BaseModel):
    """Bounded historical context retrieved for a single authorized scope."""

    scope: MemoryScope
    space_id: str
    briefing: str = ""
    context_text: str = ""
    timeline_summary: str = ""
    items: list[MemoryRecord] = Field(default_factory=list)
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    degraded: bool = False
    error: str | None = None


class BuiltMemoryContext(BaseModel):
    """Combined untrusted historical memory block injected before an agent turn."""

    enabled: bool = False
    provider_source: str = "geniffy"
    prompt_block: str = ""
    briefing_present: bool = False
    timeline_present: bool = False
    briefing_preview: str = ""
    scopes_queried: list[MemoryScope] = Field(default_factory=list)
    scopes_degraded: list[MemoryScope] = Field(default_factory=list)
    degraded_reason: str | None = None
    space_ids: dict[str, str] = Field(default_factory=dict)
    total_chars: int = 0
    memory_count: int = 0
    failed_attempts_count: int = 0
    verified_fixes_count: int = 0
    handoffs_count: int = 0
    sources_summary: list[dict[str, str]] = Field(default_factory=list)
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SanitizationResult(BaseModel):
    """Outcome of pre-transmission sanitization checks."""

    text: str
    metadata: dict[str, str] = Field(default_factory=dict)
    redacted_count: int = 0
    blocked: bool = False
    block_reason: str | None = None


class IngestedMemoryPayload(BaseModel):
    """Structured engineering memory prepared for Geniffy submission."""

    scope: MemoryScope
    event_type: MemoryEventType
    repository: str | None = None
    title: str
    summary: str
    root_cause: str = ""
    resolution: str = ""
    verification: str = ""
    files_changed: list[str] = Field(default_factory=list)
    failed_command: str = ""
    recommended_next_action: str = ""
    commit_sha: str | None = None
    session_id: str | None = None
    source_ref: str
    confidence: str = "medium"
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    importance: str = "normal"
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    labels: dict[str, str] = Field(default_factory=dict)


class StructuredHandoffPayload(BaseModel):
    """Explicit engineering handoff document saved for fresh cross-agent continuity."""

    repository: str
    branch: str = "main"
    commit_sha: str | None = None
    session_id: str | None = None
    done: str
    next_steps: str
    broken: str = "None reported."
    failed_approaches: str = "None recorded in this session."
    verified_knowledge: str
    files_changed: list[str] = Field(default_factory=list)
    evidence: str = "No test output recorded."
    verification_status: VerificationStatus = VerificationStatus.HISTORICAL


class MemoryHealthStatus(BaseModel):
    """Backend health status of the Geniffy persistent memory subsystem."""

    configured: bool
    enabled: bool
    environment: str
    connected: bool = False
    circuit_open: bool = False
    status: str = "disabled"
    detail: str | None = None
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MemoryUsageSummary(BaseModel):
    """Account/usage information normalized from Geniffy."""

    available: bool = False
    raw: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class SkillRecord(BaseModel):
    """Normalized Geniffy Skill playbook item."""

    id: int
    name: str = ""
    title: str = ""
    description: str = ""
    trigger: str = ""
    fix_summary: str = ""
    steps: list[str] = Field(default_factory=list)
    project: str | None = None
    retired: bool = False
    score: float | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class SkillsSnapshot(BaseModel):
    """Skills inventory and monthly outcome metrics for an authorized scope."""

    scope: MemoryScope
    space_id: str
    project: str | None = None
    active: list[SkillRecord] = Field(default_factory=list)
    retired: list[SkillRecord] = Field(default_factory=list)
    report: dict[str, Any] = Field(default_factory=dict)


class TimelineStateSnapshot(BaseModel):
    """Structured timeline state (now, episodes, lessons, open intentions) from Geniffy."""

    scope: MemoryScope
    space_id: str
    project: str | None = None
    now: list[dict[str, Any]] = Field(default_factory=list)
    episodes: list[dict[str, Any]] = Field(default_factory=list)
    lessons: list[dict[str, Any]] = Field(default_factory=list)
    intentions: list[dict[str, Any]] = Field(default_factory=list)
