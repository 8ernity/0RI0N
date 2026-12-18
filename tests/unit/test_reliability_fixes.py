"""Regression tests for GitHub broker token/PR safety and Geniffy retrieval ranking."""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from orion_memory import MemoryRecord, MemoryScope, RetrievedScopeContext, build_bounded_prompt_context
from orion_memory.retrieval import detect_stale_or_superseded_items, filter_and_deduplicate_items
from orion_worker import github_broker as broker_module
from orion_worker.github_broker import RealGitHubBroker

RealAsyncClient = httpx.AsyncClient


def _install_transport(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    def factory(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs.pop("follow_redirects", None)
        return RealAsyncClient(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "AsyncClient", factory)


@pytest.mark.asyncio
async def test_installation_token_is_reused_then_refreshed_before_expiry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_request(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {
            "token": f"ghs_token_{len(calls)}",
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }

    monkeypatch.setattr(broker_module, "request_installation_access_token", fake_request)
    broker = RealGitHubBroker(app_id="123", private_key_pem="pem", installation_id=42)

    await broker._ensure_token()
    await broker._ensure_token()
    assert len(calls) == 1
    assert broker.auth_token == "ghs_token_1"

    # Simulate a token close to GitHub's expiry; the next call must refresh it.
    broker._token_expires_at = time.monotonic() + 30
    await broker._ensure_token()
    assert len(calls) == 2
    assert broker.auth_token == "ghs_token_2"


@pytest.mark.asyncio
async def test_create_task_branch_422_only_succeeds_when_branch_really_exists(
    monkeypatch: pytest.MonkeyPatch,
    enable_github_writes: None,
) -> None:
    calls: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(422, json={"message": "Invalid request: base sha not found"})
        return httpx.Response(404, json={"message": "Not Found"})

    _install_transport(monkeypatch, handler)
    broker = RealGitHubBroker(auth_token="token", installation_id=None)

    with pytest.raises(httpx.HTTPStatusError):
        await broker.create_task_branch("owner/repo", "orion/fix-1", "0" * 40)

    assert ("GET", "/repos/owner/repo/git/ref/heads/orion/fix-1") in calls


@pytest.mark.asyncio
async def test_create_task_branch_422_reconciles_existing_branch(
    monkeypatch: pytest.MonkeyPatch,
    enable_github_writes: None,
) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(422, json={"message": "Reference already exists"})
        return httpx.Response(200, json={"ref": "refs/heads/orion/fix-1", "object": {"sha": "a" * 40}})

    _install_transport(monkeypatch, handler)
    broker = RealGitHubBroker(auth_token="token", installation_id=None)
    assert await broker.create_task_branch("owner/repo", "orion/fix-1", "a" * 40) == "orion/fix-1"


@pytest.mark.asyncio
async def test_reconcile_existing_pr_only_queries_open_prs(
    monkeypatch: pytest.MonkeyPatch,
    enable_github_writes: None,
) -> None:
    seen_params: dict[str, str] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_params.update(dict(request.url.params))
        # GitHub returns nothing for state=open because the old PR for this branch was closed.
        return httpx.Response(200, json=[])

    _install_transport(monkeypatch, handler)
    broker = RealGitHubBroker(auth_token="token", installation_id=None)
    assert await broker.reconcile_existing_pr("owner/repo", "orion/fix-1") is None
    assert seen_params.get("state") == "open"


@pytest.mark.asyncio
async def test_create_draft_pr_verifies_real_pr_from_github(
    monkeypatch: pytest.MonkeyPatch,
    enable_github_writes: None,
) -> None:
    calls: list[tuple[str, str]] = []
    created = {
        "number": 7,
        "title": "Fix build",
        "body": "Details",
        "head": {"ref": "orion/fix-1"},
        "base": {"ref": "main"},
        "draft": True,
        "html_url": "https://github.com/owner/repo/pull/7",
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "GET" and request.url.path.endswith("/pulls"):
            return httpx.Response(200, json=[])
        if request.method == "POST" and request.url.path.endswith("/pulls"):
            payload = json.loads(request.content)
            assert payload["draft"] is True
            return httpx.Response(201, json=created)
        if request.method == "GET" and request.url.path.endswith("/pulls/7"):
            return httpx.Response(200, json={**created, "state": "open"})
        return httpx.Response(404, json={"message": "Not Found"})

    _install_transport(monkeypatch, handler)
    broker = RealGitHubBroker(auth_token="token", installation_id=None)
    pr = await broker.create_draft_pr("owner/repo", "Fix build", "Details", "orion/fix-1")
    assert pr["number"] == 7
    assert pr["verified"] is True
    assert ("GET", "/repos/owner/repo/pulls/7") in calls


@pytest.mark.asyncio
async def test_create_draft_pr_does_not_claim_success_when_verification_fails(
    monkeypatch: pytest.MonkeyPatch,
    enable_github_writes: None,
) -> None:
    created = {
        "number": 8,
        "title": "Fix build",
        "body": "Details",
        "head": {"ref": "orion/fix-2"},
        "base": {"ref": "main"},
        "draft": True,
        "html_url": "https://github.com/owner/repo/pull/8",
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.endswith("/pulls"):
            return httpx.Response(200, json=[])
        if request.method == "POST" and request.url.path.endswith("/pulls"):
            return httpx.Response(201, json=created)
        return httpx.Response(404, json={"message": "Not Found"})

    _install_transport(monkeypatch, handler)
    broker = RealGitHubBroker(auth_token="token", installation_id=None)
    with pytest.raises(httpx.HTTPStatusError):
        await broker.create_draft_pr("owner/repo", "Fix build", "Details", "orion/fix-2")


def _rec(
    *,
    memory_id: int,
    text: str,
    labels: dict[str, str],
    scope: MemoryScope = MemoryScope.REPOSITORY,
) -> MemoryRecord:
    return MemoryRecord(
        id=memory_id, scope=scope, space_id="staging_repository_r1", text=text, labels=labels
    )


def test_retrieval_prioritizes_latest_verified_implementation_over_older_pr_reference() -> None:
    older_pr = _rec(
        memory_id=5,
        text="Opened draft PR #12 for task-9 using timeout=5s.",
        labels={
            "event_type": "repair.verified",
            "verification": "verified",
            "task_id": "task-9",
            "created_at": "2026-01-01T10:00:00+00:00",
        },
    )
    latest_fix = _rec(
        memory_id=9,
        text="Implemented bounded timeout=15s and pytest passed for task-9.",
        labels={
            "event_type": "repair.verified",
            "verification": "verified",
            "task_id": "task-9",
            "created_at": "2026-02-01T10:00:00+00:00",
        },
    )
    later_failed = _rec(
        memory_id=12,
        text="Attempted timeout=None and tests failed.",
        labels={
            "event_type": "repair.failed",
            "verification": "failed",
            "task_id": "task-9",
            "created_at": "2026-03-01T10:00:00+00:00",
        },
    )

    ranked = filter_and_deduplicate_items([later_failed, older_pr, latest_fix], max_items=10)
    assert [r.id for r in ranked] == [9, 5, 12]

    ctx = build_bounded_prompt_context(
        [
            RetrievedScopeContext(
                scope=MemoryScope.REPOSITORY,
                space_id="staging_repository_r1",
                items=[later_failed, older_pr, latest_fix],
            )
        ],
        max_total_chars=4000,
    )
    block = ctx.prompt_block
    assert block.index("Implemented bounded timeout=15s") < block.index("Opened draft PR #12")
    assert "task=task-9" in block
    assert "recorded=2026-02-01" in block


def test_retrieval_still_prioritizes_repository_scope_over_user_scope() -> None:
    repo_rec = _rec(
        memory_id=1,
        text="Repository verified fix.",
        labels={"verification": "verified", "created_at": "2026-01-01T00:00:00+00:00"},
        scope=MemoryScope.REPOSITORY,
    )
    user_rec = _rec(
        memory_id=99,
        text="User preference note.",
        labels={"verification": "verified", "created_at": "2026-12-01T00:00:00+00:00"},
        scope=MemoryScope.USER,
    )
    ranked = filter_and_deduplicate_items([user_rec, repo_rec], max_items=10)
    assert [r.scope for r in ranked] == [MemoryScope.REPOSITORY, MemoryScope.USER]


def test_stale_and_superseded_memories_are_detected_and_tagged() -> None:
    older = _rec(
        memory_id=5,
        text="Opened draft PR #12 for task-9 using timeout=5s.",
        labels={
            "verification": "verified",
            "task_id": "task-9",
            "created_at": "2026-01-01T10:00:00+00:00",
        },
    )
    newer = _rec(
        memory_id=9,
        text="Implemented bounded timeout=15s and pytest passed for task-9.",
        labels={
            "verification": "verified",
            "task_id": "task-9",
            "created_at": "2026-02-01T10:00:00+00:00",
        },
    )
    failed = _rec(
        memory_id=12,
        text="Attempted timeout=None and tests failed.",
        labels={
            "verification": "failed",
            "task_id": "task-9",
            "created_at": "2026-03-01T10:00:00+00:00",
        },
    )
    stale = _rec(memory_id=20, text="Old note without task id.", labels={"verification": "historical"})
    stale = stale.model_copy(update={"status": "superseded"})

    flagged = detect_stale_or_superseded_items([older, newer, failed, stale])
    assert flagged == {5, 12, 20}

    ctx = build_bounded_prompt_context(
        [
            RetrievedScopeContext(
                scope=MemoryScope.REPOSITORY,
                space_id="staging_repository_r1",
                items=[older, newer, failed, stale],
            )
        ],
        max_total_chars=6000,
    )
    assert ctx.prompt_block.count("STALE_OR_SUPERSEDED_VERIFY") == 3
    # The newest verified record must stay ahead of the superseded older reference.
    assert ctx.prompt_block.index(newer.text) < ctx.prompt_block.index(older.text)


@pytest.mark.asyncio
async def test_model_fallback_is_opt_in_and_chain_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from orion_orchestrator.agent_runtime import AgentExecutionRuntime
    from orion_orchestrator.gateway import resolve_default_provider_and_chain

    monkeypatch.delenv("ENABLE_MODEL_FALLBACK", raising=False)
    for key in (
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "CLOUDFLARE_API_TOKEN",
        "CLOUDFLARE_ACCOUNT_ID",
    ):
        monkeypatch.setenv(key, "test-key")

    _primary, _model, chain = resolve_default_provider_and_chain()
    assert chain == []

    runtime = AgentExecutionRuntime(allow_env_fallback=True)
    _prov, _mod, fallbacks = runtime._resolve_provider_and_model("gemini-4-hydrogen")
    assert fallbacks == []

    monkeypatch.setenv("ENABLE_MODEL_FALLBACK", "true")
    _primary, _model, chain = resolve_default_provider_and_chain()
    assert chain and len(chain) <= 8

    _prov, _mod, fallbacks = runtime._resolve_provider_and_model("gemini-4-hydrogen")
    assert fallbacks, "Explicit fallback consent must enable configured fallback candidates"
    assert len(fallbacks) <= 5
    assert len(set(fallbacks)) == len(fallbacks)
    assert ("gemini", "gemini-4-hydrogen") not in fallbacks


@pytest.mark.asyncio
async def test_provider_fallback_redacts_credentials_and_caps_attempts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from orion_orchestrator.providers.base import ErrorCategory, ModelProviderError, ModelResponse
    from orion_orchestrator.providers.registry import ProviderRegistry

    secret = "sk-supersecrettestkey1234567890abcdef"
    attempted: list[str] = []

    class FailingAdapter:
        name = "failing"

        async def complete(self, **kwargs: Any) -> Any:
            model = str(kwargs.get("model"))
            attempted.append(model)
            raise ModelProviderError(
                f"Server error for failing model with credential {secret}",
                category=ErrorCategory.SERVER_ERROR,
                retryable=True,
                cooldown_seconds=1.0,
            )

        def discover_models(self) -> list[str]:
            return []

    registry = ProviderRegistry(include_environment_defaults=False)
    registry.register(FailingAdapter())  # type: ignore[arg-type]

    caplog.set_level(logging.WARNING, logger="orion.providers")
    chain = [("failing", f"m{i}") for i in range(1, 25)] + [("failing", "m1"), ("failing", "m2")]
    with pytest.raises(ModelProviderError) as exc_info:
        await registry.complete_with_fallback(
            primary_provider="failing",
            primary_model="m0",
            messages=[{"role": "user", "content": "test"}],
            fallback_chain=chain,
        )

    assert len(attempted) == 8
    assert len(set(attempted)) == 8
    assert secret not in str(exc_info.value)
    assert secret not in caplog.text
    assert "[REDACTED]" in caplog.text

    # A provider that succeeds after the primary fails must still complete the call.
    class SuccessAdapter:
        name = "working"

        async def complete(self, **kwargs: Any) -> Any:
            return ModelResponse(content="ok", provider="working", model="good-model")

        def discover_models(self) -> list[str]:
            return []

    registry2 = ProviderRegistry(include_environment_defaults=False)
    registry2.register(FailingAdapter())  # type: ignore[arg-type]
    registry2.register(SuccessAdapter())  # type: ignore[arg-type]
    resp = await registry2.complete_with_fallback(
        primary_provider="failing",
        primary_model="m0",
        messages=[{"role": "user", "content": "test"}],
        fallback_chain=[("working", "good-model")],
    )
    assert resp.content == "ok"
    assert resp.provider == "working"


@pytest.mark.asyncio
async def test_production_broker_uses_env_installation_id_instead_of_pat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_request(**kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {
            "token": "ghs_installation_token",
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }

    fake_settings = SimpleNamespace(
        app_env="production",
        github_app_id="123",
        github_app_private_key="pem",
        github_private_key_path=None,
        enable_github_write_actions=True,
    )
    monkeypatch.setattr(broker_module, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(broker_module, "request_installation_access_token", fake_request)
    monkeypatch.setenv("GITHUB_INSTALLATION_ID", "77")

    broker = RealGitHubBroker(
        auth_token="ghp_long_lived_pat",
        app_id="123",
        private_key_pem="pem",
        installation_id=None,
    )
    await broker._ensure_token()
    assert broker.auth_token == "ghs_installation_token"
    assert broker._token_installation_id == 77
    assert len(calls) == 1

    monkeypatch.delenv("GITHUB_INSTALLATION_ID", raising=False)
    pat_broker = RealGitHubBroker(
        auth_token="ghp_long_lived_pat",
        app_id="123",
        private_key_pem="pem",
        installation_id=None,
    )
    with pytest.raises(PermissionError, match="INSTALLATION_TOKEN_REQUIRED"):
        await pat_broker._ensure_token()
