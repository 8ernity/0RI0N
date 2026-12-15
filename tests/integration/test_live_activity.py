"""Live steps: what the agent loop reports while a reply is being worked on."""

from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from orion_api.services import live_activity as live


def _fresh(session_id: str, user_id: str = "u1") -> live.LiveRun:
    live._RUNS.clear()
    return live.start_run(session_id, user_id)


def test_calls_are_reported_once_each_and_in_order() -> None:
    run = _fresh("s1")
    live.set_phase("Thinking")
    live.begin_call("github_read_file", {"path": "app/a.py", "limit": 2000})
    mid = live.snapshot("s1", "u1", 0)
    assert mid and mid["running"] and mid["current"]["tool"] == "github_read_file"
    assert mid["current"]["arguments"]["path"] == "app/a.py" and mid["calls"] == []

    live.end_call({"tool": "github_read_file", "arguments": {"path": "app/a.py"}, "status": "ok", "source_file": {"path": "app/a.py"}})
    live.begin_call("terminal_exec", {"command": "pytest -q"})
    live.end_call({"tool": "terminal_exec", "arguments": {"command": "pytest -q"}, "status": "ok", "exit_code": 1})

    first = live.snapshot("s1", "u1", 0)
    assert first and [c["tool"] for c in first["calls"]] == ["github_read_file", "terminal_exec"]
    assert first["total"] == 2 and first["current"] is None
    assert first["calls"][1]["exit_code"] == 1 and "duration_ms" in first["calls"][1]

    later = live.snapshot("s1", "u1", 1)
    assert later and [c["tool"] for c in later["calls"]] == ["terminal_exec"]

    live.finish_run(run)
    done = live.snapshot("s1", "u1", 2)
    assert done and done["running"] is False and done["calls"] == []


def test_other_users_and_unknown_sessions_see_nothing() -> None:
    _fresh("s2", "owner")
    assert live.snapshot("s2", "someone-else", 0) is None
    assert live.snapshot("missing", "owner", 0) is None


def test_failed_calls_and_secrets_are_handled_safely() -> None:
    _fresh("s3")
    live.begin_call("write_file", {"path": "x.py", "content": "a" * 10_000})
    live.end_call(None)  # the call raised
    live.begin_call("prepare_draft_pr", {"title": "t"})
    live.end_call({"tool": "prepare_draft_pr", "status": "ok", "draft_pr_payload_encrypted": "SECRET", "draft_pr_proposal": {"diff_preview": "x"}})
    snap = live.snapshot("s3", "u1", 0)
    assert snap and len(snap["calls"]) == 1
    text = str(snap)
    assert "SECRET" not in text and "diff_preview" not in text
    live.begin_call("write_file", {"path": "x.py", "content": "a" * 10_000})
    assert len(live.snapshot("s3", "u1", 0)["current"]["arguments"]["content"]) <= 300  # type: ignore[index]


@pytest.mark.asyncio
async def test_endpoint_serves_the_run_of_a_message_to_its_sender(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Runtime:
        sandbox_service = SimpleNamespace(_sessions={})

        async def run_turn(self, **_kwargs: Any) -> Any:
            live.set_phase("Thinking")
            live.begin_call("search_code", {"query": "password"})
            live.end_call({"tool": "search_code", "arguments": {"query": "password"}, "status": "ok"})
            return SimpleNamespace(content="done", reasoning=None, tool_calls=[], verification=None)

    async def fake(_workspace_id: str, _db: Any) -> Runtime:
        return Runtime()

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", fake)
    created = await auth_client.post("/api/v1/sessions", json={"title": "Live", "model": "gemini:gemini-3.1-flash-lite"})
    session_id = created.json()["id"]
    assert (await auth_client.post(f"/api/v1/sessions/{session_id}/messages", json={"content": "look"})).status_code == 201

    body = (await auth_client.get(f"/api/v1/sessions/{session_id}/activity")).json()
    assert body["known"] is True and body["running"] is False
    assert [c["tool"] for c in body["calls"]] == ["search_code"]
    after = (await auth_client.get(f"/api/v1/sessions/{session_id}/activity", params={"after": 1})).json()
    assert after["calls"] == [] and after["total"] == 1

    unknown = (await auth_client.get("/api/v1/sessions/nope/activity")).json()
    assert unknown["known"] is False and unknown["calls"] == []


@pytest.mark.asyncio
async def test_first_message_can_be_watched_under_an_id_chosen_by_the_browser(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Runtime:
        sandbox_service = SimpleNamespace(_sessions={})

        async def run_turn(self, **_kwargs: Any) -> Any:
            live.begin_call("github_file_tree", {})
            live.end_call({"tool": "github_file_tree", "status": "ok"})
            return SimpleNamespace(content="hi", reasoning=None, tool_calls=[], verification=None)

    async def fake(_workspace_id: str, _db: Any) -> Runtime:
        return Runtime()

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", fake)
    chosen = "3f2b8c1e-5d4a-4b7e-9a10-0c6d2e8f1a77"
    created = await auth_client.post(
        "/api/v1/sessions", json={"model": "gemini:gemini-3.1-flash-lite", "initial_prompt": "hello", "session_id": chosen}
    )
    assert created.status_code == 201 and created.json()["id"] == chosen
    body = (await auth_client.get(f"/api/v1/sessions/{chosen}/activity")).json()
    assert [c["tool"] for c in body["calls"]] == ["github_file_tree"]

    again = await auth_client.post("/api/v1/sessions", json={"session_id": chosen})
    assert again.status_code == 409
    bad = await auth_client.post("/api/v1/sessions", json={"session_id": "not-a-uuid"})
    assert bad.status_code == 422
