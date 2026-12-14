"""Base types, error taxonomy, and interfaces for model providers."""

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncGenerator, Protocol

_DATA_URL_RE = re.compile(r"^data:([\w.+/-]+);base64,(.+)$", re.DOTALL)


def split_content(content: Any) -> tuple[str, list[tuple[str, str]]]:
    """Splits message content into ``(text, [(mime_type, base64_data), ...])``.

    Content is either a plain string or an OpenAI-style list of ``text`` / ``image_url`` parts, which is
    the one format ORION uses internally. Adapters convert the images to their own wire format.
    """
    if content is None:
        return "", []
    if isinstance(content, str):
        return content, []
    if not isinstance(content, list):
        return str(content), []
    texts: list[str] = []
    images: list[tuple[str, str]] = []
    for part in content:
        if not isinstance(part, dict):
            texts.append(str(part))
            continue
        kind = part.get("type")
        if kind == "text":
            texts.append(str(part.get("text", "")))
        elif kind == "image_url":
            ref = part.get("image_url")
            url = ref.get("url") if isinstance(ref, dict) else ref
            match = _DATA_URL_RE.match(str(url or ""))
            if match:
                images.append((match.group(1), match.group(2)))
    return "\n".join(texts), images


def has_image_parts(messages: list[dict[str, Any]]) -> bool:
    """True when any message carries an image part."""
    return any(
        isinstance(m.get("content"), list)
        and any(isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"])
        for m in messages
    )


class ErrorCategory(str, Enum):
    RATE_LIMIT = "rate_limit"
    AUTHENTICATION = "authentication"
    QUOTA_EXHAUSTED = "quota_exhausted"
    NETWORK_TIMEOUT = "network_timeout"
    BAD_REQUEST = "bad_request"
    SERVER_ERROR = "server_error"
    CONTEXT_LENGTH = "context_length_exceeded"
    UNKNOWN = "unknown"


class ModelProviderError(Exception):
    """Base exception for model provider errors with classification."""

    def __init__(
        self,
        message: str,
        category: ErrorCategory = ErrorCategory.UNKNOWN,
        status_code: int | None = None,
        retryable: bool = False,
        cooldown_seconds: float = 0.0,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.category = category
        self.status_code = status_code
        self.retryable = retryable
        self.cooldown_seconds = cooldown_seconds


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    thought_signature: str | None = None


@dataclass
class ModelResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    reasoning: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    finish_reason: str = "stop"
    provider: str = ""
    model: str = ""


@dataclass
class StreamChunk:
    delta_text: str = ""
    delta_tool_calls: list[ToolCall] = field(default_factory=list)
    delta_reasoning: str = ""
    is_complete: bool = False
    finish_reason: str | None = None


class ProviderAdapter(Protocol):
    """Protocol implemented by all model provider integrations."""

    name: str

    async def complete(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float | None = None,
    ) -> ModelResponse: ...

    def stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[ToolDefinition] | None = None,
        temperature: float = 0.2,
        max_tokens: int = 4096,
        timeout_s: float | None = None,
    ) -> AsyncGenerator[StreamChunk, None]: ...

    async def test_connection(self, model: str | None = None) -> bool: ...

    def discover_models(self) -> list[str]: ...
