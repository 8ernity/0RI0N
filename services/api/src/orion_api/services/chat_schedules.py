"""Repeating chat tasks: next-run math, schedule limits, and due-turn execution."""

from __future__ import annotations

import asyncio
import calendar
import logging
from datetime import datetime, time, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from orion_api.db.models import ChatSchedule, Message, Session, User
from orion_api.db.session import get_session_maker
from orion_api.services.repository_source import session_source
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

REPEAT_CHOICES = ("daily", "weekdays", "weekly", "monthly", "on_push")
SCOPE_CHOICES = (
    "all",
    "ci_cd",
    "bugs",
    "secrets",
    "security_vulnerabilities",
    "dependencies",
)
SCOPE_LABELS = {
    "all": "everything",
    "ci_cd": "CI/CD",
    "bugs": "bugs",
    "secrets": "secrets",
    "security_vulnerabilities": "security vulnerabilities",
    "dependencies": "dependencies",
}
SEVERITY_CHOICES = ("low", "medium", "high", "critical")
MAX_LOOKAHEAD_DAYS = 62


def normalize_scope(values: list[str] | None) -> list[str]:
    """Keeps known automation focus choices; All overrides individual picks."""
    picked: list[str] = []
    for value in values or []:
        if value in SCOPE_CHOICES and value not in picked:
            picked.append(value)
    if not picked:
        return ["all"]
    if "all" in picked:
        return ["all"]
    return picked


def normalize_severity(value: str | None) -> str:
    return value if value in SEVERITY_CHOICES else "low"


def automation_focus_instruction(scope: list[str] | None, min_severity: str | None) -> str:
    """Appends the user's focus and severity choices to the scheduled prompt."""
    normalized_scope = normalize_scope(scope)
    severity = normalize_severity(min_severity)
    parts: list[str] = []
    if normalized_scope != ["all"]:
        parts.append(
            "focus on " + ", ".join(SCOPE_LABELS[item] for item in normalized_scope)
        )
    if severity != "low":
        parts.append(f"minimum severity {severity}")
    if not parts:
        return ""
    return "Automation focus: " + "; ".join(parts) + "."


def parse_time_of_day(value: str) -> tuple[int, int]:
    """Reads "HH:MM" into (hour, minute) and rejects anything else."""
    text = (value or "").strip()
    parts = text.split(":")
    if len(parts) != 2:
        raise ValueError("Time must look like 08:30.")
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ValueError("Time must look like 08:30.") from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("Time must be between 00:00 and 23:59.")
    return hour, minute


def resolve_zone(name: str | None) -> ZoneInfo:
    """Returns the named zone, or UTC when the name is unknown on this machine."""
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _clamped_day(anchor_day: int, year: int, month: int) -> int:
    last = calendar.monthrange(year, month)[1]
    return min(anchor_day, last)


def _repeat_allows(repeat: str, day: Any, anchor: datetime) -> bool:
    if repeat == "daily":
        return True
    if repeat == "weekdays":
        return day.weekday() < 5
    if repeat == "weekly":
        return day.weekday() == anchor.weekday()
    if repeat == "monthly":
        return day.day == _clamped_day(anchor.day, day.year, day.month)
    return False


def next_run_after(schedule: ChatSchedule, after_utc: datetime) -> datetime | None:
    """Finds the first run time strictly after `after_utc`, or None when the rule never repeats."""
    if schedule.repeat == "on_push":
        return None
    if schedule.repeat not in REPEAT_CHOICES:
        return None
    try:
        hour, minute = parse_time_of_day(schedule.time_of_day)
    except ValueError:
        return None
    zone = resolve_zone(schedule.timezone)
    local_after = after_utc.replace(tzinfo=timezone.utc).astimezone(zone)
    anchor = (schedule.created_at or after_utc).replace(tzinfo=timezone.utc).astimezone(zone)
    start_day = local_after.date()
    for offset in range(MAX_LOOKAHEAD_DAYS + 1):
        day = start_day + timedelta(days=offset)
        if not _repeat_allows(schedule.repeat, day, anchor):
            continue
        candidate = datetime.combine(day, time(hour, minute), tzinfo=zone)
        if candidate <= local_after:
            continue
        return candidate.astimezone(timezone.utc).replace(tzinfo=None)
    return None


def end_reason_after_run(
    schedule: ChatSchedule,
    next_run: datetime | None,
    now: datetime | None = None,
) -> str | None:
    """Returns why the schedule must stop, or None when it keeps going."""
    if schedule.max_runs is not None and schedule.runs_count >= schedule.max_runs:
        return "run_limit"
    if schedule.repeat == "on_push":
        # Push-driven timers have no clock-based next run; they stay active
        # until their run limit or end date is reached.
        current = now or datetime.utcnow()
        if schedule.ends_at is not None and current > schedule.ends_at:
            return "end_date"
        return None
    if next_run is None:
        return "no_next_run"
    if schedule.ends_at is not None and next_run > schedule.ends_at:
        return "end_date"
    return None


def build_schedule(
    *,
    session: Session,
    user_id: str | None,
    prompt: str,
    repeat: str,
    time_of_day: str,
    timezone_name: str,
    ends_at: datetime | None,
    max_runs: int | None,
    automation_scope: list[str] | None = None,
    min_severity: str = "low",
    now: datetime | None = None,
) -> ChatSchedule:
    """Builds a new schedule row with its first run time."""
    now = now or datetime.utcnow()
    schedule = ChatSchedule(
        id=str(uuid4()),
        session_id=session.id,
        workspace_id=session.workspace_id,
        user_id=user_id,
        prompt=prompt,
        repeat=repeat,
        time_of_day=f"{parse_time_of_day(time_of_day)[0]:02d}:{parse_time_of_day(time_of_day)[1]:02d}",
        timezone=timezone_name or "UTC",
        automation_scope_json=normalize_scope(automation_scope),
        min_severity=normalize_severity(min_severity),
        ends_at=ends_at,
        max_runs=max_runs,
        runs_count=0,
        status="active",
        created_at=now,
        updated_at=now,
    )
    next_run = next_run_after(schedule, now)
    reason = end_reason_after_run(schedule, next_run, now)
    if reason is not None:
        schedule.status = "ended"
        schedule.next_run_at = None
        return schedule
    schedule.next_run_at = next_run
    return schedule


def serialize_schedule(schedule: ChatSchedule) -> dict[str, Any]:
    """API view of a schedule."""
    return {
        "id": schedule.id,
        "session_id": schedule.session_id,
        "prompt": schedule.prompt,
        "repeat": schedule.repeat,
        "time_of_day": schedule.time_of_day,
        "timezone": schedule.timezone,
        "automation_scope": normalize_scope(schedule.automation_scope_json),
        "min_severity": normalize_severity(schedule.min_severity),
        "ends_at": schedule.ends_at,
        "max_runs": schedule.max_runs,
        "runs_count": schedule.runs_count,
        "status": schedule.status,
        "next_run_at": schedule.next_run_at,
        "last_run_at": schedule.last_run_at,
        "last_error": schedule.last_error,
    }


async def _execute_schedule(db: AsyncSession, schedule: ChatSchedule) -> None:
    """Runs the saved prompt once and posts the reply into the chat."""
    from orion_api.routes.sessions import (  # Local import avoids a circular module load.
        _load_personalization_context,
        _load_workspace_agent_permissions,
        _workspace_runtime,
    )

    session = await db.get(Session, schedule.session_id)
    if session is None or session.status != "active":
        schedule.status = "ended"
        schedule.next_run_at = None
        schedule.last_error = "The chat is gone or closed."
        return
    user = await db.get(User, schedule.user_id) if schedule.user_id else None
    scope = normalize_scope(schedule.automation_scope_json)
    severity = normalize_severity(schedule.min_severity)
    focus_instruction = automation_focus_instruction(scope, severity)
    run_prompt = (
        f"{schedule.prompt}\n\n{focus_instruction}" if focus_instruction else schedule.prompt
    )

    db.add(
        Message(
            id=str(uuid4()),
            session_id=session.id,
            role="user",
            content=schedule.prompt,
            verification_json={
                "chat_schedule_id": schedule.id,
                "scheduled_run": schedule.runs_count + 1,
                "automation_scope": scope,
                "min_severity": severity,
            },
        )
    )
    await db.flush()

    history_rows = (
        await db.scalars(
            select(Message)
            .where(Message.session_id == session.id)
            .order_by(Message.created_at.asc())
        )
    ).all()
    history = [
        {"role": m.role if m.role in ("user", "assistant") else "user", "content": m.content}
        for m in history_rows
    ]

    source = None
    if user is not None:
        try:
            source = await session_source(session, user, db)
        except Exception:  # A repo that cannot be read must not stop the chat timer.
            source = None

    runtime = await _workspace_runtime(session.workspace_id, db)
    personalization = (
        await _load_personalization_context(user.id, session.workspace_id, db) if user else {}
    )
    permissions = await _load_workspace_agent_permissions(session.workspace_id, db)

    turn = await runtime.run_turn(
        session_id=session.id,
        user_prompt=run_prompt,
        history=history,
        model=session.model,
        mode=session.mode,
        repo_context=source.context() if source else None,
        repository_source=source,
        personalization=personalization,
        agent_permissions=permissions,
    )

    session.updated_at = datetime.utcnow()
    db.add(
        Message(
            id=str(uuid4()),
            session_id=session.id,
            role="assistant",
            content=turn.content,
            reasoning_content=turn.reasoning,
            verification_json={
                "chat_schedule_id": schedule.id,
                "scheduled_run": schedule.runs_count + 1,
                "automation_scope": scope,
                "min_severity": severity,
            },
        )
    )
    schedule.runs_count += 1
    schedule.last_run_at = datetime.utcnow()
    schedule.last_error = None


async def trigger_push_schedules(
    db: AsyncSession, repo_id: str, now: datetime | None = None
) -> int:
    """Marks active on-push chat timers for a repository as due immediately.

    The repository push webhook calls this after verifying the signed delivery
    and repository ownership. The timer runner executes the queued chats.
    """
    now = now or datetime.utcnow()
    schedules = (
        await db.scalars(
            select(ChatSchedule)
            .join(Session, ChatSchedule.session_id == Session.id)
            .where(
                ChatSchedule.repeat == "on_push",
                ChatSchedule.status == "active",
                Session.repo_id == repo_id,
                Session.status == "active",
            )
        )
    ).all()
    triggered = 0
    for schedule in schedules:
        if schedule.max_runs is not None and schedule.runs_count >= schedule.max_runs:
            schedule.status = "ended"
            schedule.next_run_at = None
            schedule.updated_at = now
            continue
        if schedule.ends_at is not None and now > schedule.ends_at:
            schedule.status = "ended"
            schedule.next_run_at = None
            schedule.last_error = "The timer's end date has passed."
            schedule.updated_at = now
            continue
        schedule.next_run_at = now
        schedule.updated_at = now
        triggered += 1
    return triggered


async def run_due_schedules(limit: int = 5) -> int:
    """Runs every schedule that is due. Returns how many ran."""
    maker = get_session_maker()
    ran = 0
    async with maker() as db:
        now = datetime.utcnow()
        due = (
            await db.scalars(
                select(ChatSchedule)
                .where(
                    ChatSchedule.status == "active",
                    ChatSchedule.next_run_at.is_not(None),
                    ChatSchedule.next_run_at <= now,
                )
                .order_by(ChatSchedule.next_run_at.asc())
                .limit(limit)
            )
        ).all()
        for schedule in due:
            try:
                await _execute_schedule(db, schedule)
                ran += 1
            except Exception as exc:  # One broken chat must not stop the other timers.
                logger.exception("Chat schedule %s failed: %s", schedule.id, exc)
                schedule.last_error = f"{type(exc).__name__}: {exc}"[:900]
            now = datetime.utcnow()
            next_run = next_run_after(schedule, now)
            reason = end_reason_after_run(schedule, next_run, now)
            if reason is not None:
                schedule.status = "ended"
                schedule.next_run_at = None
            else:
                schedule.next_run_at = next_run
            schedule.updated_at = now
        await db.commit()
    return ran


async def schedule_runner_loop(interval_seconds: float = 30.0) -> None:
    """Checks for due chat schedules until the app stops."""
    while True:
        try:
            await run_due_schedules()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # Database first boot, migrations, and so on.
            logger.warning("Chat schedule runner pass failed: %s", exc)
        await asyncio.sleep(interval_seconds)
