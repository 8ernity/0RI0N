"""Unit tests for chat session naming."""

from typing import Any

import pytest
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_orchestrator.chat_titles import (
    clean_generated_title,
    fallback_chat_title,
    title_was_auto_generated,
)
from orion_orchestrator.providers.base import ModelResponse
from orion_orchestrator.providers.registry import ProviderRegistry


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("I used start.bat but ORION cannot run.", "I used start.bat but ORION cannot run"),
        ("Please fix the billing page tabs", "Fix the billing page tabs"),
        ("hi", "Casual greeting"),
        ("Hello!", "Casual greeting"),
        ("Fix OAuth redirect loop on Windows\n\nSteps:\n1. open the log", "Fix OAuth redirect loop on Windows"),
        ("", "New chat"),
    ],
)
def test_fallback_chat_title_names_the_subject(prompt: str, expected: str) -> None:
    assert fallback_chat_title(prompt) == expected


def test_fallback_chat_title_handles_images_only() -> None:
    assert fallback_chat_title("", has_images=True) == "Shared an image"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('"Redesign the billing page"', "Redesign the billing page"),
        ("Title: Fix chat names.", "Fix chat names"),
        ("Chat", ""),
        ("https://example.com", ""),
    ],
)
def test_clean_generated_title_rejects_bad_answers(raw: str, expected: str) -> None:
    assert clean_generated_title(raw) == expected


def test_title_was_auto_generated_detects_first_message_copy() -> None:
    assert title_was_auto_generated("New Session", "hello")
    assert title_was_auto_generated("Fix the login bug.", "Fix the login bug.\nMore text")
    assert not title_was_auto_generated("Windows launcher fix", "Fix the login bug.")


class _FakeAdapter:
    name = "fake"
    default_model = "fake-model"

    async def complete(self, **kwargs: Any) -> ModelResponse:
        assert "title" in kwargs["messages"][0]["content"].lower()
        return ModelResponse(content='"Windows launcher failure"', provider="fake", model="fake-model")


@pytest.mark.asyncio
async def test_propose_chat_title_uses_the_reply_for_context() -> None:
    registry = ProviderRegistry(include_environment_defaults=False)
    registry.register(_FakeAdapter())
    runtime = AgentExecutionRuntime(registry=registry, allow_env_fallback=False)
    title = await runtime.propose_chat_title(
        user_prompt="I used start.bat but ORION cannot run",
        assistant_reply="The port check failed.",
        model="fake:fake-model",
    )
    assert title == "Windows launcher failure"


@pytest.mark.asyncio
async def test_propose_chat_title_returns_none_without_a_provider() -> None:
    registry = ProviderRegistry(include_environment_defaults=False)
    runtime = AgentExecutionRuntime(registry=registry, allow_env_fallback=False)
    assert await runtime.propose_chat_title(user_prompt="hello", model="") is None
