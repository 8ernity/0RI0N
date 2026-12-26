"""Unit tests for chat automation timer frequency and end conditions."""

from datetime import datetime
from types import SimpleNamespace

from orion_api.services.chat_schedules import (
    automation_focus_instruction,
    build_schedule,
    end_reason_after_run,
    next_run_after,
    normalize_scope,
    normalize_severity,
)


def _schedule(**overrides):
    base = {
        "session": SimpleNamespace(id="session-1", workspace_id="ws-1"),
        "user_id": "user-1",
        "prompt": "check status",
        "repeat": "daily",
        "time_of_day": "09:00",
        "timezone_name": "UTC",
        "ends_at": None,
        "max_runs": None,
        "now": datetime(2026, 12, 25, 10, 0),
    }
    base.update(overrides)
    return build_schedule(**base)


def test_daily_weekday_and_monthly_repeat_rules() -> None:
    daily = _schedule()
    assert daily.next_run_at == datetime(2026, 12, 26, 9, 0)

    weekdays = _schedule(
        repeat="weekdays",
        now=datetime(2026, 12, 26, 10, 0),  # Saturday
    )
    assert weekdays.next_run_at == datetime(2026, 12, 28, 9, 0)  # Monday

    monthly = _schedule(
        repeat="monthly",
        now=datetime(2026, 1, 31, 10, 0),
    )
    assert monthly.next_run_at == datetime(2026, 2, 28, 9, 0)

    weekly = _schedule(
        repeat="weekly",
        now=datetime(2026, 12, 25, 10, 0),  # Friday
    )
    assert weekly.next_run_at == datetime(2027, 1, 1, 9, 0)


def test_timezone_controls_next_run() -> None:
    schedule = _schedule(
        timezone_name="Asia/Kolkata",
        time_of_day="09:00",
        now=datetime(2026, 12, 25, 2, 0),  # 07:30 IST
    )
    assert schedule.next_run_at == datetime(2026, 12, 25, 3, 30)


def test_end_date_and_run_limit_conditions() -> None:
    limited = _schedule(ends_at=None)
    limited.max_runs = 3
    next_run = datetime(2026, 12, 26, 9, 0)
    limited.runs_count = 2
    assert end_reason_after_run(limited, next_run) is None
    limited.runs_count = 3
    assert end_reason_after_run(limited, next_run) == "run_limit"

    dated = _schedule(ends_at=datetime(2026, 12, 26, 8, 59))
    assert dated.status == "ended"
    assert dated.next_run_at is None
    assert end_reason_after_run(dated, next_run) == "end_date"

    dated_ok = _schedule(ends_at=datetime(2026, 12, 26, 9, 0))
    assert dated_ok.status == "active"
    assert dated_ok.next_run_at == next_run
    following = next_run_after(dated_ok, next_run)
    assert following == datetime(2026, 12, 27, 9, 0)
    assert end_reason_after_run(dated_ok, following) == "end_date"


def test_immediate_run_limit_ends_without_first_run() -> None:
    schedule = _schedule(max_runs=1)
    schedule.runs_count = 1
    assert end_reason_after_run(schedule, schedule.next_run_at) == "run_limit"


def test_on_push_schedule_waits_for_push_until_end_conditions() -> None:
    schedule = _schedule(repeat="on_push", now=datetime(2026, 12, 25, 10, 0))
    assert schedule.status == "active"
    assert schedule.next_run_at is None
    assert next_run_after(schedule, datetime(2026, 12, 25, 10, 0)) is None
    assert end_reason_after_run(schedule, None, datetime(2026, 12, 25, 10, 0)) is None

    schedule.ends_at = datetime(2026, 12, 26, 9, 0)
    assert end_reason_after_run(schedule, None, datetime(2026, 12, 25, 10, 0)) is None
    assert end_reason_after_run(schedule, None, datetime(2026, 12, 26, 9, 1)) == "end_date"

    schedule.max_runs = 2
    schedule.runs_count = 2
    assert end_reason_after_run(schedule, None, datetime(2026, 12, 25, 10, 0)) == "run_limit"

    expired = _schedule(
        repeat="on_push",
        ends_at=datetime(2026, 12, 25, 9, 0),
        now=datetime(2026, 12, 25, 10, 0),
    )
    assert expired.status == "ended"
    assert expired.next_run_at is None


def test_automation_scope_and_severity_rules() -> None:
    assert normalize_scope(None) == ["all"]
    assert normalize_scope(["all", "bugs"]) == ["all"]
    assert normalize_scope(["bugs", "secrets", "bugs"]) == ["bugs", "secrets"]
    assert normalize_severity("critical") == "critical"
    assert normalize_severity("unknown") == "low"

    assert automation_focus_instruction(["all"], "low") == ""
    assert (
        automation_focus_instruction(["bugs", "secrets"], "high")
        == "Automation focus: focus on bugs, secrets; minimum severity high."
    )

    schedule = _schedule(automation_scope=["ci_cd", "bugs"], min_severity="high")
    assert schedule.automation_scope_json == ["ci_cd", "bugs"]
    assert schedule.min_severity == "high"
