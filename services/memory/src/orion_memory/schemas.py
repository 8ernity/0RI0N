"""Typed domain schemas for ORION persistent engineering memory."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator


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
    EXCHANGE_MARKER = "exchange.marker"


class AgentSource(StrEnum):
    """Coding agent that authored a shared engineering memory."""

    ORION = "orion"
    OPENCODE = "opencode"
    CODEX = "codex"
    CHATGPT = "chatgpt"


class VisibilityScope(StrEnum):
    """Explicit visibility boundary recorded alongside every engineering memory."""

    USER = "user"
    WORKSPACE = "workspace"
    REPOSITORY = "repository"
    SHARED_PROJECT = "shared_project"


class VerificationStatus(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    FAILED = "failed"
    HISTORICAL = "historical"


class MemoryApprovalPolicy(StrEnum):
    AUTO_VERIFIED_ONLY = "auto_verified_only"
    AUTO_ALL_SANITIZED = "auto_all_sanitized"
    MANUAL_APPROVAL = "manual_approval"


class ProjectIdentity(BaseModel):
    """Canonical project/repository identity and explicit Geniffy space mapping.

    Tenancy contract: ``geniffy_space_id`` is server-generated from the authenticated
    repository/workspace/user identifiers and environment. Clients never choose a space.
    """

    project_id: str
    repository_id: str
    github_repository_id: str | None = None
    repository_name: str
    repository_url: str
    geniffy_space_id: str
    environment: str = "staging"
    visibility_scope: VisibilityScope = VisibilityScope.REPOSITORY


class RepositoryIdentity(ProjectIdentity):
    """Alias emphasizing repository-scoped canonical identity."""


class EngineeringMemoryMetadata(BaseModel):
    """Unified, validated provenance metadata attached to every shared memory.

    These fields are normalized into Geniffy-supported string labels (``to_labels``);
    ORION keeps the authoritative record in PostgreSQL while Geniffy carries labels for
    cross-agent retrieval/provenance.
    """

    project_id: str | None = Field(default=None, max_length=128)
    repository_id: str | None = Field(default=None, max_length=128)
    repository_name: str | None = Field(default=None, max_length=255)
    repository_url: str | None = Field(default=None, max_length=512)
    branch: str | None = Field(default=None, max_length=120)
    commit_sha: str | None = Field(default=None, max_length=64)
    agent_source: AgentSource = AgentSource.ORION
    memory_type: str = Field(default="engineering.note", max_length=80)
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    task_id: str | None = Field(default=None, max_length=128)
    session_id: str | None = Field(default=None, max_length=128)
    confidence: str = Field(default="medium", max_length=24)
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    related_memory_ids: list[str] = Field(default_factory=list)
    visibility_scope: VisibilityScope = VisibilityScope.REPOSITORY

    def to_labels(self) -> dict[str, str]:
        """Maps metadata to Geniffy-compatible string labels only (no secrets)."""
        raw: dict[str, Any] = {
            "project_id": self.project_id,
            "repository_id": self.repository_id,
            "repository_name": self.repository_name,
            "repository_url": self.repository_url,
            "branch": self.branch,
            "commit_sha": self.commit_sha,
            "agent_source": self.agent_source.value,
            "memory_type": self.memory_type,
            "created_at": self.created_at,
            "task_id": self.task_id,
            "session_id": self.session_id,
            "confidence": self.confidence,
            "verification_status": self.verification_status.value,
            "related_memory_ids": ",".join(str(x) for x in self.related_memory_ids if x),
            "visibility_scope": self.visibility_scope.value,
        }
        return {k: str(v).strip()[:120] for k, v in raw.items() if v is not None and str(v).strip()}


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
    project_id: str | None = None
    repository_id: str | None = None
    repository_name: str | None = None
    repository_url: str | None = None
    branch: str | None = None
    agent_source: AgentSource = AgentSource.ORION
    memory_type: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    task_id: str | None = None
    related_memory_ids: list[str] = Field(default_factory=list)
    visibility_scope: VisibilityScope = VisibilityScope.REPOSITORY
    metadata: EngineeringMemoryMetadata | None = None


class StructuredHandoffPayload(BaseModel):
    """Seven-section structured engineering handoff for fresh cross-agent continuity.

    Canonical sections required by the shared-memory contract:
    Context, Objective, Completed, Decisions, Evidence, Unresolved, Next actions.
    Legacy field names (``done``, ``next_steps``, ``broken``, ``failed_approaches``,
    ``verified_knowledge``) remain accepted and are normalized into the canonical
    sections for backward compatibility.
    """

    repository: str
    branch: str = "main"
    commit_sha: str | None = None
    session_id: str | None = None
    context: str = ""
    objective: str = ""
    completed: str = ""
    decisions: str = ""
    evidence: str = "No test output recorded."
    unresolved: str = ""
    next_actions: str = ""
    source_agent: str = AgentSource.ORION.value
    destination_agent: str = "all-agents"
    project_id: str | None = None
    repository_id: str | None = None
    repository_url: str | None = None
    task_id: str | None = None
    # Legacy compatibility fields
    done: str = ""
    next_steps: str = ""
    broken: str = ""
    failed_approaches: str = ""
    verified_knowledge: str = ""
    files_changed: list[str] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.HISTORICAL

    @model_validator(mode="after")
    def _normalize_handoff_sections(self) -> "StructuredHandoffPayload":
        if not self.completed and self.done:
            self.completed = self.done
        if not self.done and self.completed:
            self.done = self.completed
        if not self.next_actions and self.next_steps:
            self.next_actions = self.next_steps
        if not self.next_steps and self.next_actions:
            self.next_steps = self.next_actions
        if not self.unresolved and self.broken:
            self.unresolved = self.broken
        if not self.broken and self.unresolved:
            self.broken = self.unresolved
        if not self.decisions and self.failed_approaches:
            self.decisions = self.failed_approaches
        if not self.failed_approaches and self.decisions:
            self.failed_approaches = self.decisions
        if not self.verified_knowledge and self.evidence:
            self.verified_knowledge = self.evidence
        if not self.objective:
            first_line = (self.completed or self.done or self.evidence or self.repository).strip().splitlines()
            self.objective = first_line[0][:400] if first_line else self.repository
        if not self.context:
            self.context = (
                f"Repository: {self.repository}; branch: {self.branch}; "
                f"source agent: {self.source_agent}; destination agent: {self.destination_agent}."
            )
        if not self.evidence:
            self.evidence = self.verified_knowledge or "No test output recorded."
        if not self.unresolved:
            self.unresolved = "None reported."
        if not self.decisions:
            self.decisions = "No architectural or repair decisions recorded."
        return self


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
