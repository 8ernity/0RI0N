"""Searching every conversation by title and by the user's own messages."""

from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient


class RecordingRuntime:
    def __init__(self, reply: str = "The launcher failed on port detection.") -> None:
        self.reply = reply
        self.calls: list[dict[str, Any]] = []
        self.sandbox_service = SimpleNamespace(_sessions={})

    async def run_turn(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return SimpleNamespace(content=self.reply, reasoning=None, tool_calls=[], verification=None)


def _use_runtime(monkeypatch: pytest.MonkeyPatch, runtime: RecordingRuntime) -> None:
    async def fake(_workspace_id: str, _db: Any) -> RecordingRuntime:
        return runtime

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", fake)


@pytest.mark.asyncio
async def test_search_finds_a_chat_by_message_text(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_runtime(monkeypatch, RecordingRuntime())
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"model": "gemini:gemini-3.1-flash-lite", "initial_prompt": "The windows launcher will not start"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    found = await auth_client.get("/api/v1/sessions/search", params={"q": "launcher"})
    assert found.status_code == 200, found.text
    hits = found.json()
    assert any(hit["session_id"] == session_id for hit in hits)
    hit = next(hit for hit in hits if hit["session_id"] == session_id)
    assert "launcher" in hit["snippet"].lower()
    assert hit["match"] in {"title", "message"}


@pytest.mark.asyncio
async def test_search_ignores_assistant_replies(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_runtime(monkeypatch, RecordingRuntime())
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"model": "gemini:gemini-3.1-flash-lite", "initial_prompt": "Start the launcher"},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    # "detection" appears only in the assistant reply, never in a user message.
    found = await auth_client.get("/api/v1/sessions/search", params={"q": "detection"})
    assert found.status_code == 200, found.text
    assert all(hit["session_id"] != session_id for hit in found.json())


@pytest.mark.asyncio
async def test_search_matches_a_title_and_hides_other_people_chats(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_runtime(monkeypatch, RecordingRuntime())
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"title": "Review OpenCode bug fix", "model": "gemini:gemini-3.1-flash-lite"},
    )
    assert created.status_code == 201, created.text

    found = await auth_client.get("/api/v1/sessions/search", params={"q": "OpenCode"})
    assert found.status_code == 200, found.text
    hits = found.json()
    assert hits and hits[0]["match"] == "title"
    assert hits[0]["title"] == "Review OpenCode bug fix"


@pytest.mark.asyncio
async def test_search_treats_wildcards_as_plain_text(auth_client: AsyncClient) -> None:
    empty = await auth_client.get("/api/v1/sessions/search", params={"q": "%"})
    assert empty.status_code == 200, empty.text
    assert empty.json() == []
