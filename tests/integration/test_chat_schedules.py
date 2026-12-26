"""Repeating chat tasks: create, read, cancel, and next-run math."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from orion_api.db.models import (
    ChatSchedule,
    Installation,
    Repository,
    Session,
    User,
    Workspace,
    WorkspaceMember,
)
from sqlalchemy import select


class RecordingRuntime:
    def __init__(self, reply: str = "done") -> None:
        self.reply = reply
        self.sandbox_service = SimpleNamespace(_sessions={})

    async def run_turn(self, **kwargs: Any) -> Any:
        return SimpleNamespace(content=self.reply, reasoning=None, tool_calls=[], verification=None)


def _use_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake(_workspace_id: str, _db: Any) -> RecordingRuntime:
        return RecordingRuntime()

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", fake)


@pytest.mark.asyncio
async def test_create_and_read_schedule(auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _use_runtime(monkeypatch)
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"model": "gemini:gemini-3.1-flash-lite", "title": "Timer test"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    saved = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "run the daily check",
            "repeat": "daily",
            "time": "09:00",
            "timezone": "UTC",
            "ends": "never",
        },
    )
    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["status"] == "active"
    assert body["next_run_at"] is not None
    assert body["repeat"] == "daily"
    assert body["automation_scope"] == ["all"]
    assert body["min_severity"] == "low"

    fetched = await auth_client.get(f"/api/v1/sessions/{session_id}/schedule")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["id"] == body["id"]


@pytest.mark.asyncio
async def test_schedule_scope_and_severity_round_trip(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_runtime(monkeypatch)
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"model": "gemini:gemini-3.1-flash-lite", "title": "Automation focus test"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    saved = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "review new changes",
            "repeat": "daily",
            "time": "09:00",
            "timezone": "UTC",
            "automation_scope": ["bugs", "secrets"],
            "min_severity": "high",
            "ends": "never",
        },
    )
    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["automation_scope"] == ["bugs", "secrets"]
    assert body["min_severity"] == "high"

    fetched = await auth_client.get(f"/api/v1/sessions/{session_id}/schedule")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["automation_scope"] == ["bugs", "secrets"]
    assert fetched.json()["min_severity"] == "high"

    invalid = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "review new changes",
            "repeat": "daily",
            "time": "09:00",
            "timezone": "UTC",
            "automation_scope": [],
            "min_severity": "urgent",
            "ends": "never",
        },
    )
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_cancel_schedule(auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _use_runtime(monkeypatch)
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"model": "gemini:gemini-3.1-flash-lite", "title": "Timer cancel"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={"prompt": "x", "repeat": "daily", "time": "09:00", "timezone": "UTC", "ends": "never"},
    )
    cancelled = await auth_client.delete(f"/api/v1/sessions/{session_id}/schedule")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"

    none = await auth_client.get(f"/api/v1/sessions/{session_id}/schedule")
    assert none.status_code == 200, none.text
    assert none.json() is None


@pytest.mark.asyncio
async def test_saving_timer_replaces_active_timer_and_validates_end(
    auth_client: AsyncClient, test_session: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_runtime(monkeypatch)
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"model": "gemini:gemini-3.1-flash-lite", "title": "Timer replace"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    first = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "first task",
            "repeat": "daily",
            "time": "09:00",
            "timezone": "UTC",
            "ends": "never",
        },
    )
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]

    second = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "first task",
            "repeat": "weekdays",
            "time": "08:30",
            "timezone": "UTC",
            "ends": "after_runs",
            "max_runs": 3,
        },
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["repeat"] == "weekdays"
    assert second_body["time_of_day"] == "08:30"
    assert second_body["max_runs"] == 3
    assert second_body["status"] == "active"

    rows = (
        await test_session.scalars(
            select(ChatSchedule).where(ChatSchedule.session_id == session_id)
        )
    ).all()
    assert {row.id: row.status for row in rows} == {
        first_id: "cancelled",
        second_body["id"]: "active",
    }
    fetched = await auth_client.get(f"/api/v1/sessions/{session_id}/schedule")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["id"] == second_body["id"]

    now = datetime.now(timezone.utc)
    past_end = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "first task",
            "repeat": "daily",
            "time": "09:00",
            "timezone": "UTC",
            "ends": "on_date",
            "ends_at": (now - timedelta(days=1)).isoformat(),
        },
    )
    assert past_end.status_code == 400
    assert past_end.json()["detail"] == "End date must be in the future."

    # Pick a time that already passed today so the next run is tomorrow; an end
    # one hour from now is therefore before the first run.
    passed_time = (now - timedelta(minutes=1)).strftime("%H:%M")
    before_first_run = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "first task",
            "repeat": "daily",
            "time": passed_time,
            "timezone": "UTC",
            "ends": "on_date",
            "ends_at": (now + timedelta(hours=1)).isoformat(),
        },
    )
    assert before_first_run.status_code == 400
    assert "before its first run" in before_first_run.json()["detail"]

    # A valid end date is normalised to UTC and replaces the previous timer.
    ze_offset = timezone(timedelta(hours=5, minutes=30))
    valid_end = now + timedelta(days=10)
    saved = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "first task",
            "repeat": "daily",
            "time": "08:30",
            "timezone": "UTC",
            "ends": "on_date",
            "ends_at": valid_end.astimezone(ze_offset).isoformat(),
        },
    )
    assert saved.status_code == 201, saved.text
    saved_body = saved.json()
    assert saved_body["status"] == "active"
    assert saved_body["id"] != second_body["id"]
    row = await test_session.get(ChatSchedule, saved_body["id"])
    assert row is not None
    assert row.ends_at is not None
    assert abs((row.ends_at - valid_end.replace(tzinfo=None)).total_seconds()) < 2
    active_rows = (
        await test_session.scalars(
            select(ChatSchedule).where(
                ChatSchedule.session_id == session_id,
                ChatSchedule.status == "active",
            )
        )
    ).all()
    assert [item.id for item in active_rows] == [saved_body["id"]]


@pytest.mark.asyncio
async def test_on_push_schedule_requires_repo_and_rejects_without_one(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_runtime(monkeypatch)
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"model": "gemini:gemini-3.1-flash-lite", "title": "No repo push timer"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    response = await auth_client.post(
        f"/api/v1/sessions/{session_id}/schedule",
        json={
            "prompt": "check the push",
            "repeat": "on_push",
            "time": "09:00",
            "timezone": "UTC",
            "ends": "never",
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Attach a repository to this chat before using On push."


@pytest.mark.asyncio
async def test_push_webhook_queues_on_push_chat_schedule(
    auth_client: AsyncClient, test_session: Any
) -> None:
    import hashlib
    import hmac
    import json

    from orion_api.config import get_settings

    user = (await test_session.scalars(select(User))).first()
    assert user is not None
    workspace = Workspace(id=str(uuid4()), name="Push timer workspace")
    installation = Installation(
        id=str(uuid4()),
        workspace_id=workspace.id,
        github_installation_id=555,
        active=True,
        verified_at=datetime.utcnow(),
    )
    repo = Repository(
        id=str(uuid4()),
        workspace_id=workspace.id,
        installation_id=installation.id,
        github_repo_id=777,
        full_name="owner/push-timer",
        default_branch="main",
        enabled=True,
        enable_monitoring=True,
        monitoring_config_json={
            "scan_frequency": "daily",
            "monitored_branches": ["main"],
            "active_scanners": ["sast"],
        },
    )
    session_row = Session(
        id=str(uuid4()),
        workspace_id=workspace.id,
        repo_id=repo.id,
        user_id=user.id,
        title="Push timer chat",
        model="gemini:gemini-3.1-flash-lite",
    )
    test_session.add_all(
        [
            workspace,
            installation,
            repo,
            session_row,
            WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="admin"),
        ]
    )
    await test_session.commit()

    saved = await auth_client.post(
        f"/api/v1/sessions/{session_row.id}/schedule",
        json={
            "prompt": "check the latest push",
            "repeat": "on_push",
            "time": "09:00",
            "timezone": "UTC",
            "ends": "never",
        },
    )
    assert saved.status_code == 201, saved.text
    body = saved.json()
    assert body["repeat"] == "on_push"
    assert body["status"] == "active"
    assert body["next_run_at"] is None

    push_body = json.dumps(
        {
            "installation": {"id": 555},
            "repository": {"id": 777, "full_name": repo.full_name},
            "ref": "refs/heads/main",
            "after": "a" * 40,
        }
    ).encode()
    signature = hmac.new(
        get_settings().github_webhook_secret.encode(), push_body, hashlib.sha256
    ).hexdigest()
    response = await auth_client.post(
        "/api/v1/webhooks/github",
        content=push_body,
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": str(uuid4()),
            "X-Hub-Signature-256": "sha256=" + signature,
        },
    )
    assert response.status_code == 202, response.text

    row = await test_session.get(ChatSchedule, body["id"])
    assert row is not None
    await test_session.refresh(row)
    assert row.status == "active"
    assert row.next_run_at is not None
    assert abs((row.next_run_at - datetime.utcnow()).total_seconds()) < 60
