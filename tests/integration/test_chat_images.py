"""Image attachments on chat messages: validation, storage, retrieval and what the model receives."""

import base64
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from orion_orchestrator.agent_runtime import ImageInputError
from orion_orchestrator.providers.anthropic import AnthropicAdapter
from orion_orchestrator.providers.base import has_image_parts, split_content
from orion_orchestrator.providers.gemini import GeminiAdapter

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _image(name: str = "shot.png", data: bytes = PNG) -> dict[str, str]:
    return {"name": name, "mime_type": "image/png", "data_base64": _b64(data)}


class RecordingRuntime:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.error = error
        self.sandbox_service = SimpleNamespace(_sessions={})

    async def run_turn(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(content="I can see it.", reasoning=None, tool_calls=[], verification=None)


def _use_runtime(monkeypatch: pytest.MonkeyPatch, runtime: RecordingRuntime) -> None:
    async def fake(_workspace_id: str, _db: Any) -> RecordingRuntime:
        return runtime

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", fake)


async def _session(client: AsyncClient) -> str:
    response = await client.post(
        "/api/v1/sessions",
        json={"title": "Images", "model": "gemini:gemini-3.1-flash-lite", "mode": "autonomous"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.asyncio
async def test_image_only_message_is_stored_listed_served_and_sent_to_the_model(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = RecordingRuntime()
    _use_runtime(monkeypatch, runtime)
    session_id = await _session(auth_client)

    sent = await auth_client.post(f"/api/v1/sessions/{session_id}/messages", json={"attachments": [_image()]})
    assert sent.status_code == 201, sent.text

    call = runtime.calls[0]
    assert call["user_prompt"] == "Please look at the attached image(s)."
    assert call["images"] == [{"mime_type": "image/png", "data_base64": _b64(PNG), "name": "shot.png"}]

    messages = (await auth_client.get(f"/api/v1/sessions/{session_id}/messages")).json()
    user = next(m for m in messages if m["role"] == "user")
    assert user["content"] == ""
    [attachment] = user["attachments"]
    assert (attachment["name"], attachment["mime_type"], attachment["size_bytes"]) == ("shot.png", "image/png", len(PNG))
    assert "data" not in attachment and "data_base64" not in attachment

    served = await auth_client.get(f"/api/v1/sessions/{session_id}/attachments/{attachment['id']}")
    assert served.status_code == 200
    assert served.content == PNG
    assert served.headers["content-type"] == "image/png"
    assert served.headers["x-content-type-options"] == "nosniff"


@pytest.mark.asyncio
async def test_earlier_images_are_only_noted_in_history(auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = RecordingRuntime()
    _use_runtime(monkeypatch, runtime)
    session_id = await _session(auth_client)
    url = f"/api/v1/sessions/{session_id}/messages"
    await auth_client.post(url, json={"content": "What is this?", "attachments": [_image("a.png")]})
    await auth_client.post(url, json={"content": "And now?"})

    second = runtime.calls[1]
    assert second["images"] == []
    assert any("[Attached image: a.png]" in item["content"] for item in second["history"])


@pytest.mark.asyncio
async def test_first_message_of_a_new_session_can_carry_images(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = RecordingRuntime()
    _use_runtime(monkeypatch, runtime)
    created = await auth_client.post(
        "/api/v1/sessions",
        json={"model": "gemini:gemini-3.1-flash-lite", "initial_attachments": [_image("first.png")]},
    )
    assert created.status_code == 201, created.text
    assert created.json()["title"] == "Shared an image"
    assert runtime.calls[0]["images"][0]["name"] == "first.png"
    messages = (await auth_client.get(f"/api/v1/sessions/{created.json()['id']}/messages")).json()
    assert messages[0]["attachments"][0]["name"] == "first.png"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("attachments", "status_code"),
    [
        ([{"name": "x.svg", "data_base64": _b64(b"<svg onload=alert(1)></svg>")}], 415),
        ([{"name": "x.png", "data_base64": _b64(b"not an image at all")}], 415),
        ([{"name": "x.png", "data_base64": "###not-base64###"}], 422),
        ([_image(f"{i}.png") for i in range(5)], 422),
        ([_image("big.png", PNG + b"\x00" * (6 * 1024 * 1024))], 422),  # over the per-image size cap
        ([_image(f"{i}.png", PNG + b"\x00" * (5 * 1024 * 1024 + 400 * 1024)) for i in range(3)], 413),  # over the total cap
    ],
)
async def test_bad_attachments_are_refused_before_anything_is_saved(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, attachments: list[dict[str, str]], status_code: int
) -> None:
    runtime = RecordingRuntime()
    _use_runtime(monkeypatch, runtime)
    session_id = await _session(auth_client)
    response = await auth_client.post(f"/api/v1/sessions/{session_id}/messages", json={"attachments": attachments})
    assert response.status_code == status_code
    assert runtime.calls == []
    assert (await auth_client.get(f"/api/v1/sessions/{session_id}/messages")).json() == []


@pytest.mark.asyncio
async def test_empty_message_without_images_is_refused(auth_client: AsyncClient) -> None:
    session_id = await _session(auth_client)
    response = await auth_client.post(f"/api/v1/sessions/{session_id}/messages", json={"content": "   "})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_model_without_vision_gives_a_readable_error_and_saves_nothing(
    auth_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = RecordingRuntime(error=ImageInputError("The selected model (groq:x) cannot read images."))
    _use_runtime(monkeypatch, runtime)
    session_id = await _session(auth_client)
    response = await auth_client.post(
        f"/api/v1/sessions/{session_id}/messages", json={"content": "look", "attachments": [_image()]}
    )
    assert response.status_code == 400
    assert "cannot read images" in response.json()["detail"]
    assert (await auth_client.get(f"/api/v1/sessions/{session_id}/messages")).json() == []


@pytest.mark.asyncio
async def test_unknown_attachment_is_404(auth_client: AsyncClient) -> None:
    session_id = await _session(auth_client)
    assert (await auth_client.get(f"/api/v1/sessions/{session_id}/attachments/nope")).status_code == 404


def test_split_content_reads_text_and_image_parts() -> None:
    content = [
        {"type": "text", "text": "hi"},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_b64(JPEG)}"}},
    ]
    text, images = split_content(content)
    assert text == "hi"
    assert images == [("image/jpeg", _b64(JPEG))]
    assert split_content("plain") == ("plain", [])
    assert has_image_parts([{"role": "user", "content": content}])
    assert not has_image_parts([{"role": "user", "content": "plain"}])


def test_anthropic_and_gemini_receive_images_in_their_own_format() -> None:
    content = [
        {"type": "text", "text": "what is this"},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{_b64(PNG)}"}},
    ]
    messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": content}]

    _, formatted = AnthropicAdapter(api_key="k")._format_messages(messages)
    blocks = formatted[0]["content"]
    assert blocks[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": _b64(PNG)}}
    assert blocks[1] == {"type": "text", "text": "what is this"}

    request = GeminiAdapter(api_key="k")._format_request(messages, None, 0.2, 100)
    parts = request["contents"][0]["parts"]
    assert parts[0] == {"inlineData": {"mimeType": "image/png", "data": _b64(PNG)}}
    assert parts[1] == {"text": "what is this"}
