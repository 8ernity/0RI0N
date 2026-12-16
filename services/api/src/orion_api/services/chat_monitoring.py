"""Chat-driven continuous monitoring commands and vulnerability alert posting."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Literal
from uuid import uuid4

from orion_api.db.models import (
    Message,
    NotificationRecord,
    Repository,
    SecurityScan,
    Session,
    VulnerabilityFinding,
)
from orion_api.services.monitoring import enqueue_scan, monitored_branches
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_QUESTION_PREFIX_RE = re.compile(r"^\s*(?:why|how|what|when|where|who|is|are|does|do)\b", re.IGNORECASE)
_DISABLE_MONITORING_RE = re.compile(
    r"\b(?:stop|disable|pause|turn\s+off|cancel|end|unsubscribe(?:\s+from)?)\b"
    r".{0,48}\b(?:monitoring|scanning|scans|vulnerability\s+alerts?|alerts)\b",
    re.IGNORECASE,
)
_ENABLE_MONITORING_RE = re.compile(
    r"(?:\b(?:start|enable|begin|turn\s+on|activate|setup|set\s+up|schedule|keep)\b"
    r".{0,48}\b(?:monitoring|scanning|scans|vulnerability\s+checks?)\b"
    r"|\bmonitor\s+(?:this\s+)?(?:repo|repository)\b"
    r"|\b(?:scan|check)\s+(?:this\s+)?(?:repo|repository)\s+(?:every\s*day|daily)\b)",
    re.IGNORECASE,
)


def parse_monitoring_command(prompt: str) -> tuple[Literal["enable", "disable"], str] | None:
    """Detects explicit chat instructions to start or stop continuous repo monitoring."""
    text = (prompt or "").strip()
    if not text or len(text) > 500 or _QUESTION_PREFIX_RE.match(text):
        return None

    if _DISABLE_MONITORING_RE.search(text):
        return ("disable", "daily")

    if _ENABLE_MONITORING_RE.search(text):
        lower = text.lower()
        if "hourly" in lower or "every hour" in lower:
            freq = "hourly"
        elif "weekly" in lower or "every week" in lower:
            freq = "weekly"
        else:
            freq = "daily"
        return ("enable", freq)

    return None


async def apply_chat_monitoring_command(
    db: AsyncSession,
    *,
    session: Session,
    repo: Repository,
    action: Literal["enable", "disable"],
    frequency: str = "daily",
) -> dict[str, Any]:
    """Updates repo monitoring config from chat, binds alert_session_id, and enqueues baseline scan."""
    config = dict(repo.monitoring_config_json or {})
    if action == "disable":
        repo.enable_monitoring = False
        config["read_only_enrollment"] = False
        repo.monitoring_config_json = config
        return {"enabled": False, "scan_frequency": config.get("scan_frequency", "daily")}

    branches = config.get("monitored_branches") or [repo.default_branch or "main"]
    scanners = config.get("active_scanners") or ["dependencies", "secrets", "code", "workflows"]
    repo.enable_monitoring = True
    config.update(
        {
            "read_only_enrollment": True,
            "scan_frequency": frequency,
            "monitored_branches": branches,
            "active_scanners": scanners,
            "alert_session_id": session.id,
            "alert_user_id": session.user_id,
        }
    )
    repo.monitoring_config_json = config

    jobs = []
    for branch in monitored_branches(repo):
        job = await enqueue_scan(db, repo, branch, "baseline", key=None)
        jobs.append(job)

    return {
        "enabled": True,
        "scan_frequency": frequency,
        "branches": monitored_branches(repo),
        "baseline_scan_ids": [j.id for j in jobs],
    }


def _scan_severity(scan: SecurityScan) -> tuple[str, str]:
    if (scan.critical_count or 0) > 0:
        return ("critical_vulnerability", "critical")
    if (scan.high_count or 0) > 0:
        return ("vulnerability_detected", "high")
    if (scan.medium_count or 0) > 0:
        return ("vulnerability_detected", "medium")
    return ("vulnerability_detected", "warning")


async def post_scan_findings_to_session(
    db: AsyncSession,
    repo: Repository,
    scan: SecurityScan,
) -> Message | None:
    """Posts a chat message with a Fix with ORION card + desktop notification when a monitored scan finds vulnerabilities."""
    config = repo.monitoring_config_json or {}
    session_id = config.get("alert_session_id")
    if not session_id or scan.status not in ("completed", "partial") or (scan.findings_count or 0) <= 0:
        return None

    session = await db.get(Session, str(session_id))
    if not session or session.workspace_id != repo.workspace_id:
        return None

    # Idempotency guard so retried worker runs do not post duplicate alert messages.
    existing_msgs = (
        await db.scalars(
            select(Message)
            .where(Message.session_id == session.id, Message.role == "assistant")
            .order_by(desc(Message.created_at))
            .limit(20)
        )
    ).all()
    for prev in existing_msgs:
        alert = (prev.verification_json or {}).get("monitoring_alert")
        if isinstance(alert, dict) and alert.get("scan_id") == scan.id:
            return prev

    findings = (
        await db.scalars(
            select(VulnerabilityFinding)
            .where(
                VulnerabilityFinding.repo_id == repo.id,
                VulnerabilityFinding.status == "open",
            )
            .order_by(
                desc(VulnerabilityFinding.severity == "critical"),
                desc(VulnerabilityFinding.severity == "high"),
                desc(VulnerabilityFinding.severity == "medium"),
                desc(VulnerabilityFinding.last_seen_at),
            )
            .limit(10)
        )
    ).all()
    if not findings:
        return None

    breakdown_parts = []
    if scan.critical_count:
        breakdown_parts.append(f"{scan.critical_count} critical")
    if scan.high_count:
        breakdown_parts.append(f"{scan.high_count} high")
    if scan.medium_count:
        breakdown_parts.append(f"{scan.medium_count} medium")
    if scan.low_count:
        breakdown_parts.append(f"{scan.low_count} low")
    breakdown = ", ".join(breakdown_parts) or f"{scan.findings_count} total"

    lines = [
        f"### Security Monitoring Alert — `{repo.full_name}`",
        "",
        f"Continuous scan on branch **`{scan.branch}`** (`{scan.commit_sha[:7]}`) detected **{scan.findings_count} vulnerability finding(s)** ({breakdown}):",
        "",
    ]
    for f in findings:
        loc = f"`{f.file_path}:{f.line_start}`" if f.line_start else f"`{f.file_path}`"
        lines.append(f"- **[{f.severity.upper()}]** {f.title} ({loc})")
    if not findings:
        lines.append("- View full scan results in **Security Command Center**.")
    lines.extend(["", "Click **Fix with ORION** below to remediate these vulnerabilities and prepare a Draft PR."])

    msg_id = str(uuid4())
    msg = Message(
        id=msg_id,
        session_id=session.id,
        role="assistant",
        content="\n".join(lines),
        verification_json={
            "monitoring_alert": {
                "repo_id": repo.id,
                "repo_full_name": repo.full_name,
                "scan_id": scan.id,
                "branch": scan.branch,
                "commit_sha": scan.commit_sha,
                "findings_count": scan.findings_count,
                "critical_count": scan.critical_count,
                "high_count": scan.high_count,
                "medium_count": scan.medium_count,
                "low_count": scan.low_count,
                "status": "detected",
            }
        },
    )
    session.updated_at = datetime.utcnow()
    db.add(msg)
    await db.flush()

    target_user_id = config.get("alert_user_id") or session.user_id
    if target_user_id:
        source_ref = f"chat_scan:{scan.id}:{session.id}"
        existing_notif = await db.scalar(
            select(NotificationRecord.id).where(
                NotificationRecord.user_id == str(target_user_id),
                NotificationRecord.source_ref == source_ref,
            )
        )
        if not existing_notif:
            evt, sev = _scan_severity(scan)
            db.add(
                NotificationRecord(
                    user_id=str(target_user_id),
                    workspace_id=repo.workspace_id,
                    repo_id=repo.id,
                    event_type=evt,
                    severity=sev,
                    title=f"ORION sent a message · {repo.full_name}",
                    message=f"{scan.findings_count} vulnerability finding(s) detected on {scan.branch} ({breakdown}). Click to open chat & Fix with ORION.",
                    source_ref=source_ref,
                    metadata_json={
                        "session_id": session.id,
                        "message_id": msg.id,
                        "scan_id": scan.id,
                        "repo_id": repo.id,
                        "repo_full_name": repo.full_name,
                        "findings_count": scan.findings_count,
                    },
                )
            )
    return msg
