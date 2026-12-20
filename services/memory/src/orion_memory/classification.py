"""Classification and verification rules for ORION engineering memories."""

from __future__ import annotations

import re
from typing import Any

from orion_memory.schemas import (
    MemoryEventType,
    MemoryScope,
    VerificationStatus,
)

_TRIVIAL_CHAT_RE = re.compile(
    r"^(?:hi|hello|hey|ok|okay|hmm|thanks|thank you|oi|yo|test|ping)[.!?\s]*$",
    re.IGNORECASE,
)
_ZERO_FAILURE_RE = re.compile(r"\b0\s+(?:failed|failures?|errors?)\b")
_ZERO_PASSED_RE = re.compile(r"\b0\s+passed\b")


def has_confirmed_failure_evidence(evidence: dict[str, Any] | None) -> bool:
    """Returns True only when actual checks, tests, or build commands explicitly failed."""
    if not evidence:
        return False

    if any(
        evidence.get(flag) is False
        for flag in ("tests_passed", "checks_passed", "build_passed", "verification_passed")
    ):
        return True

    tests_status = str(evidence.get("tests_status") or "").strip().lower()
    if tests_status in {"failed", "error", "timed_out"}:
        return True

    outcome = str(evidence.get("outcome") or "").strip().lower()
    return outcome in {"failed", "error", "blocked"}


def has_positive_verification_evidence(evidence: dict[str, Any] | None) -> bool:
    """Returns True only when concrete verification evidence proves a fix or remediation succeeded.

    Merely generating code, editing files, preparing a patch, or opening a draft PR is NOT verification.
    """
    if not evidence or has_confirmed_failure_evidence(evidence):
        return False

    if str(evidence.get("tests_status") or "").strip().lower() == "passed":
        return True

    if any(
        evidence.get(flag) is True
        for flag in (
            "tests_passed",
            "checks_passed",
            "build_passed",
            "verification_passed",
            "pr_merged",
            "security_remediation_verified",
        )
    ):
        return True

    outcome = str(evidence.get("outcome") or "").strip().lower()
    if outcome in {"verified", "passed", "merged", "resolved_verified"}:
        return True

    test_summary = str(evidence.get("verification_summary") or "").strip().lower()
    test_summary = _ZERO_PASSED_RE.sub("", _ZERO_FAILURE_RE.sub("", test_summary))
    return bool(
        test_summary
        and any(kw in test_summary for kw in ("passed", "verified cleanly", "checks green"))
        and not any(kw in test_summary for kw in ("failed", "failure", "error"))
    )


def classify_engineering_event(
    *,
    requested_event_type: MemoryEventType | str,
    scope: MemoryScope | str,
    title: str,
    summary: str,
    evidence: dict[str, Any] | None = None,
) -> tuple[MemoryEventType, VerificationStatus, str, str]:
    """Determines `(event_type, verification_status, confidence, importance)` for an event.

    Strictly distinguishes:
    - VERIFIED: supported by positive passing tests/checks/merge evidence
    - FAILED: confirmed test/check/build failure (REPAIR_FAILED)
    - UNVERIFIED: untested patch/claim (never marked as verified OR failed)
    - HISTORICAL: investigation, architecture note, or handoff without passing test gate
    """
    event = MemoryEventType(requested_event_type)
    scope_enum = MemoryScope(scope)
    evidence_dict = evidence or {}

    if event in (
        MemoryEventType.REPAIR_VERIFIED,
        MemoryEventType.CI_FAILURE_RESOLVED,
        MemoryEventType.SECURITY_FINDING_RESOLVED,
    ):
        if has_positive_verification_evidence(evidence_dict):
            return event, VerificationStatus.VERIFIED, "high", "high"
        if has_confirmed_failure_evidence(evidence_dict):
            return MemoryEventType.REPAIR_FAILED, VerificationStatus.FAILED, "high", "high"
        return event, VerificationStatus.UNVERIFIED, "low", "normal"

    if event == MemoryEventType.REPAIR_FAILED:
        if has_confirmed_failure_evidence(evidence_dict):
            return MemoryEventType.REPAIR_FAILED, VerificationStatus.FAILED, "high", "high"
        return MemoryEventType.REPAIR_FAILED, VerificationStatus.UNVERIFIED, "medium", "normal"

    if event == MemoryEventType.SESSION_HANDOFF:
        if has_positive_verification_evidence(evidence_dict):
            return MemoryEventType.SESSION_HANDOFF, VerificationStatus.VERIFIED, "high", "high"
        if has_confirmed_failure_evidence(evidence_dict):
            return MemoryEventType.SESSION_HANDOFF, VerificationStatus.FAILED, "high", "high"
        return MemoryEventType.SESSION_HANDOFF, VerificationStatus.HISTORICAL, "high", "high"

    if event == MemoryEventType.PULL_REQUEST_MERGED:
        return (
            MemoryEventType.PULL_REQUEST_MERGED,
            VerificationStatus.VERIFIED
            if evidence_dict.get("pr_merged", True)
            else VerificationStatus.UNVERIFIED,
            "high",
            "high",
        )

    if event in (
        MemoryEventType.ARCHITECTURE_DECISION,
        MemoryEventType.USER_PREFERENCE_UPDATED,
        MemoryEventType.WORKSPACE_STANDARD_UPDATED,
    ):
        status = (
            VerificationStatus.VERIFIED
            if scope_enum in (MemoryScope.USER, MemoryScope.WORKSPACE)
            else VerificationStatus.HISTORICAL
        )
        return event, status, "high", "normal"

    if event == MemoryEventType.INVESTIGATION_COMPLETED:
        return event, VerificationStatus.HISTORICAL, "medium", "normal"

    if event == MemoryEventType.EXCHANGE_MARKER:
        return event, VerificationStatus.HISTORICAL, "high", "normal"

    # TASK_COMPLETED
    if has_positive_verification_evidence(evidence_dict):
        return MemoryEventType.TASK_COMPLETED, VerificationStatus.VERIFIED, "high", "normal"
    if has_confirmed_failure_evidence(evidence_dict):
        return MemoryEventType.REPAIR_FAILED, VerificationStatus.FAILED, "high", "high"
    if str(evidence_dict.get("tests_status") or "").lower() == "not_run":
        return MemoryEventType.TASK_COMPLETED, VerificationStatus.UNVERIFIED, "low", "normal"
    return MemoryEventType.TASK_COMPLETED, VerificationStatus.HISTORICAL, "medium", "normal"


def should_remember_event(
    *,
    event_type: MemoryEventType | str,
    title: str,
    summary: str,
    verification_status: VerificationStatus | None = None,
    require_verified_for_repairs: bool = False,
) -> tuple[bool, str | None]:
    """Filters out trivial, empty, or policy-excluded events before creating memory sync jobs."""
    clean_title = (title or "").strip()
    clean_summary = (summary or "").strip()

    if not clean_summary or len(re.sub(r"\W+", "", clean_summary)) < 16:
        return False, "summary_too_short"
    if _TRIVIAL_CHAT_RE.match(clean_summary) or _TRIVIAL_CHAT_RE.match(clean_title):
        return False, "trivial_conversation"

    ev = MemoryEventType(event_type)
    if (
        require_verified_for_repairs
        and ev == MemoryEventType.REPAIR_VERIFIED
        and verification_status != VerificationStatus.VERIFIED
    ):
        return False, "repair_missing_verification_evidence"

    return True, None
