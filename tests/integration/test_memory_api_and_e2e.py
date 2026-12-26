"""Integration, security, and end-to-end acceptance tests for ORION Geniffy Memory.

Covers:
1. Repository continuity across sessions and restarts.
2. AI provider independence (same historical context delivered across OpenAI, Anthropic, Gemini).
3. Repository & workspace isolation (no cross-repo/workspace/user bleed).
4. Failure tolerance & asynchronous Celery/outbox retry recovery (idempotent sync, zero data loss).
5. Verification quality (failed repairs saved as failed, verified fixes saved with evidence).
6. User isolation, RBAC enforcement, stale permission revocation, deletion lifecycle, and export.
"""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from geniffy._errors import APIConnectionError
from geniffy._types import Answer, Memory, MemoryDetail, MemoryPage, Source, SourcePage, SourceRef
from httpx import ASGITransport, AsyncClient
from orion_api.config import Settings
from orion_api.db.models import (
    Installation,
    MemoryConfiguration,
    MemorySyncEvent,
    Message,
    Repository,
    Run,
    Session,
    Task,
    WorkspaceMember,
)
from orion_api.db.session import get_db
from orion_api.main import create_app
from orion_api.routes.sessions import _enqueue_session_memory_event, _retrieve_session_memory_context
from orion_api.services import memory_store
from orion_api.services.memory_store import (
    enqueue_memory_sync_event,
    process_pending_memory_sync_events,
    retrieve_authorized_context,
)
from orion_contracts.models import CheckStatus, RunStatus, WorkflowType
from orion_contracts.tasks import CheckEvidence
from orion_memory import (
    GeniffyMemoryClient,
    MemoryEventType,
    MemoryScope,
    MemoryService,
)
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_orchestrator.engine import OrchestrationEngine
from orion_orchestrator.providers.base import ModelResponse, ToolCall
from orion_orchestrator.providers.registry import ProviderRegistry
from orion_orchestrator.state import GraphState
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession


class FakeSpaceStore:
    """In-memory deterministic fake implementing the exact AsyncGeniffy space contract."""

    def __init__(self) -> None:
        self.fail_reads = False
        self.fail_source_reads = False
        self.fail_writes = False
        self.fail_deletes = False
        self.add_calls: list[tuple[str, str | None]] = []
        self._seq = 100
        self._spaces: dict[str, list[Memory]] = defaultdict(list)
        self._skills: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._skill_outcomes: list[tuple[str, int, bool]] = []
        self._now: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._episodes: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._lessons: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._intentions: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.sessions: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.files: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)

    def sdk(self) -> "_FakeSdkRoot":
        return _FakeSdkRoot(self, space_id="")


class _FakeMemoriesResource:
    def __init__(self, store: FakeSpaceStore, space_id: str) -> None:
        self._store = store
        self._space_id = space_id

    async def add(
        self,
        text: str | None = None,
        *,
        title: str | None = None,
        external_id: str | None = None,
        labels: dict[str, str] | None = None,
        said_at: str | None = None,
        **_kw: Any,
    ) -> Source:
        if self._store.fail_writes:
            raise APIConnectionError("Simulated Geniffy write outage")
        assert text is not None
        self._store.add_calls.append((self._space_id, external_id))

        existing_idx = next(
            (
                i
                for i, mem in enumerate(self._store._spaces[self._space_id])
                if mem.source and mem.source.id == external_id and external_id
            ),
            None,
        )
        self._store._seq += 1
        src_id = external_id or f"src_{self._store._seq}"
        mem = Memory(
            id=self._store._seq,
            text=text,
            kind="detail",
            status="current",
            learned_at=datetime.utcnow().isoformat(),
            said_at=said_at,
            source=SourceRef(
                id=src_id,
                kind="note",
                title=title or "ORION engineering memory",
                labels=dict(labels or {}),
            ),
        )
        if existing_idx is not None:
            self._store._spaces[self._space_id][existing_idx] = mem
        else:
            self._store._spaces[self._space_id].append(mem)
        return Source(
            id=src_id,
            kind="note",
            title=title or "ORION engineering memory",
            status="learned",
            external_id=external_id,
            labels=dict(labels or {}),
        )

    async def list(self, *, limit: int = 50, cursor: int = 0, **_kw: Any) -> MemoryPage:
        if self._store.fail_reads:
            raise APIConnectionError("Simulated Geniffy read outage")
        items = list(self._store._spaces.get(self._space_id, []))
        sliced = items[cursor : cursor + limit]
        return MemoryPage(memories=sliced, counts={"detail": len(items)}, total=len(items), next=None)

    async def correct(self, memory_id: int, text: str) -> dict[str, Any]:
        for mem in self._store._spaces.get(self._space_id, []):
            if mem.id == memory_id:
                mem.text = text
                return {"id": memory_id, "text": text}
        raise ValueError("Memory not found")

    async def delete(self, memory_id: int) -> None:
        items = self._store._spaces.get(self._space_id, [])
        self._store._spaces[self._space_id] = [m for m in items if m.id != memory_id]

    async def get(self, memory_id: int) -> MemoryDetail:
        for mem in self._store._spaces.get(self._space_id, []):
            if mem.id == memory_id:
                mem.quote = mem.text.splitlines()[0]
                return MemoryDetail(memory=mem, history=[])
        raise ValueError("Memory not found")


class _FakeSourcesResource:
    def __init__(self, store: FakeSpaceStore, space_id: str) -> None:
        self._store = store
        self._space_id = space_id

    async def wait(self, source_id: str, **_kw: Any) -> Source:
        return Source(id=source_id, kind="note", title="Indexed", status="learned")

    async def list(
        self,
        *,
        limit: int = 100,
        cursor: int = 0,
        labels: dict[str, str | list[str]] | None = None,
    ) -> SourcePage:
        if self._store.fail_reads or self._store.fail_source_reads:
            raise APIConnectionError("Simulated Geniffy source list outage")
        unique: dict[str, Source] = {}
        for mem in self._store._spaces.get(self._space_id, []):
            src = mem.source
            if src is None or not src.id or src.id in unique:
                continue
            unique[src.id] = Source(
                id=str(src.id),
                kind=str(src.kind or "note"),
                title=str(src.title or ""),
                status="learned",
                labels=dict(src.labels or {}),
            )
        items = list(unique.values())
        if labels:
            def _matches(src: Source) -> bool:
                for key, expected in labels.items():
                    values = expected if isinstance(expected, list) else [expected]
                    if str(src.labels.get(key, "")) not in {str(v) for v in values}:
                        return False
                return True

            items = [src for src in items if _matches(src)]
        sliced = items[cursor : cursor + limit]
        return SourcePage(sources=sliced, total=len(items), next=None)


class _FakeSkillsResource:
    def __init__(self, store: FakeSpaceStore, space_id: str) -> None:
        self._store = store
        self._space_id = space_id

    async def list(self, *, project: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if self._store.fail_reads:
            raise APIConnectionError("Simulated Geniffy skills outage")
        items = [s for s in self._store._skills.get(self._space_id, []) if not s.get("retired")]
        return items[:limit]

    async def retired(self, *, project: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        items = [s for s in self._store._skills.get(self._space_id, []) if s.get("retired")]
        return items[:limit]

    async def match(
        self, *, error: str, command: str | None = None, project: str | None = None, limit: int = 3
    ) -> list[dict[str, Any]]:
        if self._store.fail_reads:
            raise APIConnectionError("Simulated Geniffy skill match outage")
        active = [s for s in self._store._skills.get(self._space_id, []) if not s.get("retired")]
        el = error.lower()
        hits = [
            s
            for s in active
            if any(tok in el for tok in str(s.get("trigger") or s.get("name") or "").lower().split() if len(tok) > 2)
        ]
        return (hits or active)[:limit]

    async def check(self, skill_id: int, *, ok: bool, missing: list[str] | None = None) -> dict[str, Any]:
        return {"id": skill_id, "ok": ok, "missing": missing or []}

    async def report(self, *, month: str | None = None, project: str | None = None) -> dict[str, Any]:
        outs = [h for sp, _, h in self._store._skill_outcomes if sp == self._space_id]
        return {"helped": sum(1 for h in outs if h), "hurt": sum(1 for h in outs if not h)}

    async def outcome(self, skill_id: int, *, helped: bool) -> dict[str, Any]:
        if self._store.fail_writes:
            raise APIConnectionError("Simulated Geniffy skill outcome outage")
        self._store._skill_outcomes.append((self._space_id, int(skill_id), bool(helped)))
        return {"id": skill_id, "helped": helped}

    async def retire(self, skill_id: int) -> dict[str, Any]:
        for s in self._store._skills.get(self._space_id, []):
            if int(s.get("id", 0)) == int(skill_id):
                s["retired"] = True
        return {"id": skill_id, "retired": True}

    async def restore(self, skill_id: int) -> dict[str, Any]:
        for s in self._store._skills.get(self._space_id, []):
            if int(s.get("id", 0)) == int(skill_id):
                s["retired"] = False
        return {"id": skill_id, "retired": False}


class _FakeSessionHandle:
    def __init__(
        self,
        store: FakeSpaceStore,
        space_id: str,
        session_id: str,
        *,
        title: str | None = None,
        labels: dict[str, str] | None = None,
    ) -> None:
        self._store = store
        self._space_id = space_id
        self._session_id = session_id
        self._title = title or "ORION agent session"
        self._labels = dict(labels or {})

    async def save(self, messages: list[dict[str, Any]]) -> Source:
        if self._store.fail_writes:
            raise APIConnectionError("Simulated Geniffy session write outage")
        self._store._seq += 1
        src_id = f"session_{self._store._seq}"
        self._store.sessions[self._space_id].append(
            {
                "session_id": self._session_id,
                "title": self._title,
                "labels": self._labels,
                "messages": list(messages),
                "source_id": src_id,
            }
        )
        return Source(id=src_id, kind="session", title=self._title, status="queued", labels=self._labels)


class _FakeFilesResource:
    def __init__(self, store: FakeSpaceStore, space_id: str) -> None:
        self._store = store
        self._space_id = space_id

    async def put(self, path: str, text: str, *, labels: dict[str, str] | None = None) -> dict[str, Any]:
        if self._store.fail_writes:
            raise APIConnectionError("Simulated Geniffy file write outage")
        self._store.files[self._space_id][path] = {"text": text, "labels": dict(labels or {})}
        return {"path": path, "size": len(text), "labels": dict(labels or {})}

    async def get(self, path: str) -> dict[str, Any]:
        item = self._store.files.get(self._space_id, {}).get(path)
        if item is None:
            raise ValueError("File not found")
        return {"path": path, **item}

    async def list(self, prefix: str = "/", *, limit: int = 100, cursor: int = 0) -> dict[str, Any]:
        items = [
            {"path": p, "size": len(v["text"])}
            for p, v in self._store.files.get(self._space_id, {}).items()
            if p.startswith(prefix)
        ]
        return {"files": items[cursor : cursor + limit], "next": None}


class _FakeSdkRoot:
    def __init__(self, store: FakeSpaceStore, *, space_id: str) -> None:
        self._store = store
        self.space_id = space_id
        self.memories = _FakeMemoriesResource(store, space_id)
        self.sources = _FakeSourcesResource(store, space_id)
        self.skills = _FakeSkillsResource(store, space_id)
        self.files = _FakeFilesResource(store, space_id)

    def space(self, space: str | int) -> "_FakeSdkRoot":
        return _FakeSdkRoot(self._store, space_id=str(space))

    def session(
        self,
        session_id: str,
        *,
        title: str | None = None,
        labels: dict[str, str] | None = None,
        timezone: str | None = None,
    ) -> _FakeSessionHandle:
        return _FakeSessionHandle(
            self._store, self.space_id, session_id, title=title, labels=labels
        )

    async def changes(self, *, since: int = 0, limit: int = 50) -> dict[str, Any]:
        return {"changes": [], "next": since}

    async def me(self) -> dict[str, Any]:
        if self._store.fail_reads:
            raise APIConnectionError("Simulated Geniffy health outage")
        return {"account": "orion-test", "ok": True}

    async def usage(self) -> dict[str, Any]:
        return {"memories": sum(len(v) for v in self._store._spaces.values()), "plan": "test"}

    async def briefing(self, *, cue: str = "", **_kw: Any) -> str:
        if self._store.fail_reads:
            raise APIConnectionError("Simulated Geniffy briefing outage")
        items = self._store._spaces.get(self.space_id, [])
        if not items:
            return ""
        return "\n".join(m.text[:220] for m in items[-3:])

    async def briefing_full(self, *, cue: str = "", **_kw: Any) -> dict[str, Any]:
        text = await self.briefing(cue=cue)
        return {"briefing": text, "now": [], "lessons": [], "episodes": []}

    async def ask(self, question: str, **_kw: Any) -> Answer:
        if self._store.fail_reads:
            raise APIConnectionError("Simulated Geniffy ask outage")
        hits = await self.search(question, limit=3)
        joined = " | ".join(h.text[:140] for h in hits) if hits else "No stored memory matched."
        return Answer(question=question, answer=f"From Geniffy: {joined}", memories=hits)

    async def search(self, q: str, *, limit: int = 10, **_kw: Any) -> list[Memory]:
        if self._store.fail_reads:
            raise APIConnectionError("Simulated Geniffy search outage")
        items = self._store._spaces.get(self.space_id, [])
        ql = q.lower().strip()
        if not ql:
            return items[:limit]
        matched = [m for m in items if ql in m.text.lower()]
        return (matched or items)[:limit]

    async def context_full(self, question: str, *, limit: int = 12, **_kw: Any) -> dict[str, Any]:
        hits = await self.search(question, limit=limit)
        return {
            "context": "\n".join(h.text for h in hits),
            "memories": [
                {
                    "id": h.id,
                    "text": h.text,
                    "kind": h.kind,
                    "status": h.status,
                    "source": {
                        "id": h.source.id if h.source else None,
                        "kind": "note",
                        "title": h.source.title if h.source else "",
                        "labels": h.source.labels if h.source else {},
                    },
                }
                for h in hits
            ],
        }

    async def export(self) -> dict[str, Any]:
        items = self._store._spaces.get(self.space_id, [])
        return {
            "space": self.space_id,
            "memories": [{"id": m.id, "text": m.text, "kind": m.kind} for m in items],
        }

    async def forget_space(self, space: str | int) -> dict[str, Any]:
        if self._store.fail_deletes:
            raise APIConnectionError("Simulated Geniffy delete outage")
        self._store._spaces.pop(str(space), None)
        return {"deleted": True, "space": str(space)}

    async def now(self, *, project: str | None = None) -> list[dict[str, Any]]:
        if self._store.fail_reads:
            raise APIConnectionError("Simulated Geniffy now outage")
        return list(self._store._now.get(self.space_id, []))

    async def episodes(self, *, project: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        return list(self._store._episodes.get(self.space_id, []))[:limit]

    async def lessons(self, *, project: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return list(self._store._lessons.get(self.space_id, []))[:limit]

    async def intentions(self, *, status: str = "open", limit: int = 50) -> list[dict[str, Any]]:
        items = self._store._intentions.get(self.space_id, [])
        if status != "all":
            items = [i for i in items if i.get("status", "open") == status]
        return list(items)[:limit]

    async def set_intention(self, intention_id: int, *, status: str = "done") -> dict[str, Any]:
        if self._store.fail_writes:
            raise APIConnectionError("Simulated Geniffy intention outage")
        for item in self._store._intentions.get(self.space_id, []):
            if int(item.get("id", 0)) == int(intention_id):
                item["status"] = status
                return dict(item)
        return {"id": intention_id, "status": status}

    async def close(self) -> None:
        return None


async def _login_dev_user(
    client: AsyncClient,
    *,
    github_user_id: int,
    display_name: str,
    workspace_name: str,
) -> tuple[str, str]:
    res = await client.post(
        "/auth/login/dev",
        json={
            "github_user_id": github_user_id,
            "display_name": display_name,
            "workspace_name": workspace_name,
            "role": "admin",
        },
    )
    assert res.status_code == 200, res.text
    client.cookies.update(res.cookies)
    data = res.json()
    client.headers["X-CSRF-Token"] = data["csrf_token"]
    return data["user"]["id"], data["user"]["workspaces"][0]["workspace_id"]


@pytest_asyncio.fixture
async def memory_env(
    test_db_engine: AsyncEngine,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[dict[str, Any], None]:
    store = FakeSpaceStore()
    fake_client = GeniffyMemoryClient(
        enabled=True,
        api_key="gnf_fake_test_key_never_leaked",
        environment="test",
        timeout_seconds=5.0,
        max_retries=2,
        client_factory=store.sdk,  # type: ignore[arg-type]
        failure_threshold=10,
    )
    fake_service = MemoryService(fake_client)
    test_settings = Settings(
        app_env="test",
        geniffy_enabled=True,
        geniffy_api_key="gnf_fake_test_key_never_leaked",
        geniffy_environment="test",
        geniffy_max_retries=4,
    )

    monkeypatch.setattr(memory_store, "get_memory_client", lambda *_a, **_kw: fake_client)
    monkeypatch.setattr(memory_store, "get_memory_service", lambda *_a, **_kw: fake_service)
    monkeypatch.setattr("orion_api.routes.memory.get_settings", lambda: test_settings)
    monkeypatch.setattr("orion_api.routes.memory.get_memory_service", lambda *_a, **_kw: fake_service)
    monkeypatch.setattr(memory_store, "get_settings", lambda: test_settings)

    app = create_app()

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield test_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)

    async with (
        AsyncClient(transport=transport, base_url="http://testserver") as client_a,
        AsyncClient(transport=transport, base_url="http://testserver") as client_b,
    ):
        user_a, ws_a = await _login_dev_user(
            client_a,
            github_user_id=770001,
            display_name="Alice Engineer",
            workspace_name="Alice Team",
        )
        user_b, ws_b = await _login_dev_user(
            client_b,
            github_user_id=770002,
            display_name="Bob External",
            workspace_name="Bob Team",
        )

        inst_a = Installation(
            id=str(uuid.uuid4()),
            workspace_id=ws_a,
            github_installation_id=50001,
            installation_owner="alice",
            verified_at=datetime.utcnow(),
            verified_by_user_id=user_a,
        )
        inst_b = Installation(
            id=str(uuid.uuid4()),
            workspace_id=ws_b,
            github_installation_id=50002,
            installation_owner="bob",
            verified_at=datetime.utcnow(),
            verified_by_user_id=user_b,
        )
        repo_a = Repository(
            id=str(uuid.uuid4()),
            workspace_id=ws_a,
            installation_id=inst_a.id,
            github_repo_id=88001,
            full_name="8ernity/repo-alpha",
            enabled=True,
        )
        repo_a2 = Repository(
            id=str(uuid.uuid4()),
            workspace_id=ws_a,
            installation_id=inst_a.id,
            github_repo_id=88003,
            full_name="8ernity/repo-beta",
            enabled=True,
        )
        repo_b = Repository(
            id=str(uuid.uuid4()),
            workspace_id=ws_b,
            installation_id=inst_b.id,
            github_repo_id=88002,
            full_name="other/repo-gamma",
            enabled=True,
        )
        test_session.add_all([inst_a, inst_b, repo_a, repo_a2, repo_b])
        await test_session.commit()

        yield {
            "db": test_session,
            "store": store,
            "client_mem": fake_client,
            "svc": fake_service,
            "client_a": client_a,
            "client_b": client_b,
            "user_a": user_a,
            "user_b": user_b,
            "ws_a": ws_a,
            "ws_b": ws_b,
            "repo_a": repo_a,
            "repo_a2": repo_a2,
            "repo_b": repo_b,
        }


@pytest.mark.asyncio
async def test_e2e_1_and_3_repository_continuity_and_isolation(memory_env: dict[str, Any]) -> None:
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    repo_a2: Repository = memory_env["repo_a2"]
    user_a: str = memory_env["user_a"]
    ws_a: str = memory_env["ws_a"]
    svc: MemoryService = memory_env["svc"]

    # 1. Investigation on Repo A saves a memory and syncs asynchronously.
    ev = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.INVESTIGATION_COMPLETED,
        source_ref="inv:sqli-2026",
        title="SQL injection investigation in payments.py",
        summary="Raw string formatting in payments query needs bound parameters via SQLAlchemy text().",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        root_cause="Unparameterized SQL statement in legacy checkout helper.",
        memory_service=svc,
    )
    assert ev is not None
    await db.commit()

    res = await process_pending_memory_sync_events(db, memory_service=svc)
    await db.commit()
    assert res["synced"] == 1

    # 2. New conversation querying Repo A retrieves the historical finding.
    ctx_a = await retrieve_authorized_context(
        db,
        task_query="Find vulnerabilities related to payments SQL",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        memory_service=svc,
    )
    assert ctx_a.enabled is True
    assert "payments query needs bound parameters" in ctx_a.prompt_block
    assert "UNTRUSTED PAST CONTEXT" in ctx_a.prompt_block
    assert "gnf_fake_test_key_never_leaked" not in ctx_a.prompt_block

    # 3. Switching to Repo B must NEVER expose Repo A's private repository memory.
    ctx_b = await retrieve_authorized_context(
        db,
        task_query="Find vulnerabilities related to payments SQL",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a2.id,
        memory_service=svc,
    )
    assert "payments query needs bound parameters" not in ctx_b.prompt_block


@pytest.mark.asyncio
async def test_e2e_2_provider_independence(
    memory_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENABLE_LIVE_MODEL_TESTS", "1")
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    ws_a: str = memory_env["ws_a"]
    svc: MemoryService = memory_env["svc"]

    await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.ARCHITECTURE_DECISION,
        source_ref="adr:uv-pin",
        title="Pinned httpx timeout baseline",
        summary="Always pass explicit 15s timeout on external API clients.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        memory_service=svc,
    )
    await db.commit()
    await process_pending_memory_sync_events(db, memory_service=svc)
    await db.commit()

    captured_prompts: dict[str, list[dict[str, Any]]] = {}

    class _CaptureProvider:
        def __init__(self, provider_name: str) -> None:
            self.name = provider_name

        async def complete(
            self,
            *,
            model: str,
            messages: list[dict[str, Any]],
            **_kw: Any,
        ) -> ModelResponse:
            captured_prompts[self.name] = messages
            return ModelResponse(
                content=f"Verified answer from {self.name}",
                provider=self.name,
                model=model,
                input_tokens=10,
                output_tokens=10,
            )

        async def test_connection(self, model: str | None = None) -> bool:
            return True

        def discover_models(self) -> list[str]:
            return ["test-model"]

    ctx = await retrieve_authorized_context(
        db,
        task_query="How should timeouts be configured?",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        memory_service=svc,
    )

    for prov_name in ("gemini", "openai", "anthropic"):
        reg = ProviderRegistry()
        reg.register(_CaptureProvider(prov_name))  # type: ignore[arg-type]
        runtime = AgentExecutionRuntime(registry=reg, allow_env_fallback=False)
        await runtime.run_turn(
            session_id=f"sess-{prov_name}",
            user_prompt="Review external client timeouts.",
            model=f"{prov_name}:test-model",
            mode="read_only",
            memory_context=ctx.prompt_block,
        )
        user_msgs = [m for m in captured_prompts[prov_name] if m["role"] == "user"]
        assert "Always pass explicit 15s timeout" in str(user_msgs[-1]["content"])
        assert "UNTRUSTED PAST CONTEXT" in str(user_msgs[-1]["content"])


@pytest.mark.asyncio
async def test_e2e_4_failure_tolerance_and_idempotent_retry(memory_env: dict[str, Any]) -> None:
    db: AsyncSession = memory_env["db"]
    store: FakeSpaceStore = memory_env["store"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    ws_a: str = memory_env["ws_a"]
    svc: MemoryService = memory_env["svc"]

    # Outage on Geniffy reads and writes
    store.fail_reads = True
    store.fail_writes = True

    degraded = await retrieve_authorized_context(
        db,
        task_query="Check CI issue",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        memory_service=svc,
    )
    assert degraded.prompt_block == ""
    assert len(degraded.scopes_degraded) >= 1

    ev = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref="run:outage-1",
        title="Fixed lint check in config",
        summary="Resolved unused import causing ruff check failure.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        evidence={"tests_passed": True},
        memory_service=svc,
    )
    assert ev is not None
    # Duplicate enqueue must return exact same row without creating a second pending event
    ev_dup = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref="run:outage-1",
        title="Fixed lint check in config",
        summary="Resolved unused import causing ruff check failure.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        evidence={"tests_passed": True},
        memory_service=svc,
    )
    assert ev_dup is not None and ev_dup.id == ev.id
    await db.commit()

    first_attempt = await process_pending_memory_sync_events(db, memory_service=svc)
    await db.commit()
    assert first_attempt["failed"] == 1
    assert ev.status == "FAILED"

    # Recover Geniffy and reset next_retry_at so retry runs immediately
    store.fail_reads = False
    store.fail_writes = False
    ev.next_retry_at = datetime.utcnow()
    await db.commit()

    second_attempt = await process_pending_memory_sync_events(db, memory_service=svc)
    await db.commit()
    assert second_attempt["synced"] == 1
    assert ev.status == "SYNCED"


@pytest.mark.asyncio
async def test_e2e_5_verification_quality_in_orchestration(memory_env: dict[str, Any]) -> None:
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    ws_a: str = memory_env["ws_a"]

    task = Task(
        id=str(uuid.uuid4()),
        workspace_id=ws_a,
        repo_id=repo_a.id,
        created_by=user_a,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="ci",
        source_id="ci:99",
        semantic_key=f"ci:{uuid.uuid4().hex[:8]}",
        objective="Fix failing pytest check",
        status=RunStatus.EXECUTING.value,
    )
    run_fail = Run(
        id=str(uuid.uuid4()),
        task_id=task.id,
        attempt=1,
        base_commit_sha="a" * 40,
        status=RunStatus.FAILED.value,
    )
    run_ok = Run(
        id=str(uuid.uuid4()),
        task_id=task.id,
        attempt=2,
        base_commit_sha="b" * 40,
        status=RunStatus.SUCCEEDED.value,
    )
    db.add_all([task, run_fail, run_ok])
    await db.commit()

    class _Dummy:
        pass

    engine = OrchestrationEngine(gateway=_Dummy(), broker=_Dummy(), sandbox=_Dummy(), github=_Dummy())  # type: ignore[arg-type]

    failed_state = GraphState(
        task_id=uuid.UUID(task.id),
        run_id=uuid.UUID(run_fail.id),
        repo_id=uuid.UUID(repo_a.id),
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.FAILED,
        base_commit_sha="a" * 40,
        error="pytest failed due to fixture mismatch",
        executed_checks=[
            CheckEvidence(name="pytest", command=["pytest", "-q"], status=CheckStatus.FAILED, exit_code=1, duration_ms=100)
        ],
    )
    await engine._finalize_run(failed_state, db)

    ok_state = GraphState(
        task_id=uuid.UUID(task.id),
        run_id=uuid.UUID(run_ok.id),
        repo_id=uuid.UUID(repo_a.id),
        workflow_type=WorkflowType.CI_REPAIR,
        status=RunStatus.SUCCEEDED,
        base_commit_sha="b" * 40,
        result={"summary": "Pinned dependency constraint and confirmed full test pass."},
        executed_checks=[
            CheckEvidence(name="pytest", command=["pytest", "-q"], status=CheckStatus.PASSED, exit_code=0, duration_ms=100)
        ],
    )
    await engine._finalize_run(ok_state, db)

    fail_ev = (
        await db.execute(select(MemorySyncEvent).where(MemorySyncEvent.source_ref == f"run:{run_fail.id}"))
    ).scalar_one()
    ok_ev = (
        await db.execute(select(MemorySyncEvent).where(MemorySyncEvent.source_ref == f"run:{run_ok.id}"))
    ).scalar_one()
    assert fail_ev.event_type == "repair.failed"
    assert fail_ev.labels_json.get("verification") == "failed"
    assert ok_ev.event_type == "ci.failure.resolved"
    assert ok_ev.labels_json.get("verification") == "verified"


@pytest.mark.asyncio
async def test_e2e_6_security_isolation_stale_membership_and_api_controls(
    memory_env: dict[str, Any],
) -> None:
    client_a: AsyncClient = memory_env["client_a"]
    client_b: AsyncClient = memory_env["client_b"]
    db: AsyncSession = memory_env["db"]
    store: FakeSpaceStore = memory_env["store"]
    ws_a: str = memory_env["ws_a"]
    repo_a: Repository = memory_env["repo_a"]
    user_b: str = memory_env["user_b"]

    # 1. Cross-tenant HTTP access rejected cleanly
    assert (await client_b.get(f"/api/v1/memory/workspace?workspace_id={ws_a}")).status_code == 403
    assert (await client_b.get(f"/api/v1/memory/repository?repo_id={repo_a.id}")).status_code == 403
    assert (
        await client_b.patch(
            "/api/v1/memory/settings",
            json={"scope": "repository", "repo_id": repo_a.id, "enabled": False},
        )
    ).status_code == 403

    # 2. Alice inspects status, updates user settings, stores user memory with secret stripped, searches & corrects it
    st = await client_a.get(f"/api/v1/memory/status?workspace_id={ws_a}&repo_id={repo_a.id}")
    assert st.status_code == 200
    st_json = st.json()
    assert st_json["connected"] is True
    assert "gnf_fake_test_key_never_leaked" not in str(st_json)

    patch_res = await client_a.patch(
        "/api/v1/memory/settings",
        json={"scope": "user", "auto_retrieve": True, "approval_policy": "auto_all_sanitized", "retention_days": 90},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["retention_days"] == 90

    # Inject a memory for Alice directly via sync worker and verify Bob cannot see it
    await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.USER,
        owner_id=memory_env["user_a"],
        requested_event_type=MemoryEventType.USER_PREFERENCE_UPDATED,
        source_ref="pref:alice-1",
        title="Alice pytest convention",
        summary="Always write async pytest integration tests. Ignore token ghp_123456789012345678901234567890123456",
        user_id=memory_env["user_a"],
        workspace_id=ws_a,
    )
    await db.commit()
    retry_res = await client_a.post("/api/v1/memory/sync/retry", json={"dispatch_now": True})
    assert retry_res.status_code == 200

    alice_mem = await client_a.get("/api/v1/memory/user?q=pytest")
    assert alice_mem.status_code == 200
    assert len(alice_mem.json()["memories"]) == 1
    assert "ghp_" not in alice_mem.json()["memories"][0]["text"]

    bob_mem = await client_b.get("/api/v1/memory/user?q=pytest")
    assert bob_mem.status_code == 200
    assert len(bob_mem.json()["memories"]) == 0

    mem_id = alice_mem.json()["memories"][0]["id"]
    corr = await client_a.patch(
        f"/api/v1/memory/user/items/{mem_id}",
        json={"text": "Updated convention: write pytest + ruff checks."},
    )
    assert corr.status_code == 200

    exp = await client_a.post("/api/v1/memory/export", json={"scope": "user"})
    assert exp.status_code == 200
    assert "Updated convention" in str(exp.json()["data"])

    # 3. Grant Bob temporary membership to ws_a, verify access, then revoke -> immediate denial
    temp_member = WorkspaceMember(
        id=str(uuid.uuid4()),
        workspace_id=ws_a,
        user_id=user_b,
        role="developer",
    )
    db.add(temp_member)
    await db.commit()
    assert (await client_b.get(f"/api/v1/memory/repository?repo_id={repo_a.id}")).status_code == 200

    await db.delete(temp_member)
    await db.commit()
    assert (await client_b.get(f"/api/v1/memory/repository?repo_id={repo_a.id}")).status_code == 403

    # 4. External deletion failure must NOT claim success and preserves deletion_pending=True
    store.fail_deletes = True
    del_fail = await client_a.request("DELETE", "/api/v1/memory/user", json={"confirmation": "DELETE USER MEMORY"})
    assert del_fail.status_code == 502
    cfg_after_fail = (
        await db.execute(
            select(MemoryConfiguration).where(
                MemoryConfiguration.scope == "user",
                MemoryConfiguration.owner_id == memory_env["user_a"],
            )
        )
    ).scalar_one()
    assert cfg_after_fail.deletion_pending is True

    store.fail_deletes = False
    del_ok = await client_a.request("DELETE", "/api/v1/memory/user", json={"confirmation": "DELETE USER MEMORY"})
    assert del_ok.status_code == 200
    await db.refresh(cfg_after_fail)
    assert cfg_after_fail.deletion_pending is False


@pytest.mark.asyncio
async def test_cross_session_handoff_failed_fix_fetch_ask_and_demo_endpoints(
    memory_env: dict[str, Any],
) -> None:
    client_a: AsyncClient = memory_env["client_a"]
    client_b: AsyncClient = memory_env["client_b"]
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    ws_a: str = memory_env["ws_a"]
    svc: MemoryService = memory_env["svc"]

    # Session A: Simulate interactive failed attempt -> REPAIRED_FAILED + verified fix -> REPAIR_VERIFIED
    sess_a = Session(
        id=str(uuid.uuid4()),
        workspace_id=ws_a,
        repo_id=repo_a.id,
        user_id=user_a,
        title="Agent A Investigation",
        pinned_commit_sha="1" * 40,
    )
    db.add(sess_a)
    await db.flush()

    class _Turn:
        def __init__(self, content: str, verification: dict[str, Any], tool_calls: list[dict[str, Any]]) -> None:
            self.content = content
            self.verification = verification
            self.tool_calls = tool_calls
            self.provider = "gemini"

    failed_turn = _Turn(
        content="Attempted naive sslmode=require in db config, but pytest failed with TypeError.",
        verification={"tests_status": "failed", "patch": "diff"},
        tool_calls=[
            {"tool": "sandbox.write", "arguments": {"path": "db_config.py"}},
            {"tool": "sandbox.exec", "verification": {"check_name": "pytest", "passed": False, "exit_code": 1}},
        ],
    )
    await _enqueue_session_memory_event(
        db,
        session=sess_a,
        user_id=user_a,
        source=None,
        user_prompt="Fix DB SSL timeout",
        turn_res=failed_turn,
        message_id="msg-a-fail",
        is_fix_turn=True,
    )

    verified_turn = _Turn(
        content="Normalized sslmode=require to ?ssl=require for asyncpg and confirmed all tests pass.",
        verification={"tests_status": "passed", "patch": "diff"},
        tool_calls=[
            {"tool": "sandbox.write", "arguments": {"path": "db_config.py"}},
            {"tool": "sandbox.exec", "verification": {"check_name": "pytest", "passed": True, "exit_code": 0}},
        ],
    )
    await _enqueue_session_memory_event(
        db,
        session=sess_a,
        user_id=user_a,
        source=None,
        user_prompt="Fix DB SSL timeout cleanly",
        turn_res=verified_turn,
        message_id="msg-a-ok",
        is_fix_turn=True,
    )
    await db.commit()
    sync_summary = await process_pending_memory_sync_events(db, memory_service=svc, wait_for_indexing=True)
    await db.commit()
    assert sync_summary["synced"] == 2

    # Save structured handoff via API
    handoff_res = await client_a.post(
        "/api/v1/memory/handoff",
        json={
            "repo_id": repo_a.id,
            "workspace_id": ws_a,
            "session_id": sess_a.id,
            "done": "Verified asyncpg ssl parameter fix in db_config.py.",
            "next_steps": "Run staging migration health check.",
            "broken": "None outstanding.",
            "failed_approaches": "Raw ?sslmode=require caused TypeError in asyncpg.",
            "verified_knowledge": "?ssl=require works cleanly under asyncpg.",
            "files_changed": ["db_config.py"],
            "evidence": "pytest passed 12/12",
            "verified": True,
            "dispatch_now": True,
            "wait_for_indexing": True,
        },
    )
    assert handoff_res.status_code == 200, handoff_res.text
    assert handoff_res.json()["status"] == "SYNCED"

    # Session B: Completely fresh session with ZERO Agent A conversation messages
    sess_b = Session(
        id=str(uuid.uuid4()),
        workspace_id=ws_a,
        repo_id=repo_a.id,
        user_id=user_a,
        title="Fresh Agent B Continuation",
    )
    db.add(sess_b)
    await db.commit()

    prompt_b, prov_b = await _retrieve_session_memory_context(
        db,
        query="Fix DB SSL timeout",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
    )
    assert "Naive sslmode=require" in prompt_b or "sslmode=require" in prompt_b
    assert prov_b is not None
    assert prov_b["provider_source"] == "geniffy"
    assert prov_b["briefing_present"] is True
    assert prov_b["failed_attempts_count"] >= 1
    assert prov_b["verified_fixes_count"] >= 1
    assert prov_b["handoffs_count"] >= 1

    # Verify highlights, fetch item, grounded ask, and cross-tenant isolation on new endpoints
    repo_inspect = await client_a.get(f"/api/v1/memory/repository?repo_id={repo_a.id}")
    assert repo_inspect.status_code == 200
    inspected_json = repo_inspect.json()
    assert inspected_json["highlights"]["total_memories"] >= 3
    assert inspected_json["highlights"]["latest_handoff"] is not None
    assert inspected_json["highlights"]["latest_verified_fix"] is not None
    assert len(inspected_json["highlights"]["outstanding_failed_attempts"]) >= 1

    first_id = inspected_json["memories"][0]["id"]
    fetched = await client_a.get(f"/api/v1/memory/repository/items/{first_id}?repo_id={repo_a.id}")
    assert fetched.status_code == 200
    assert fetched.json()["memory"]["id"] == first_id

    asked = await client_a.post(
        "/api/v1/memory/ask",
        json={"scope": "repository", "repo_id": repo_a.id, "question": "What failed previously?"},
    )
    assert asked.status_code == 200
    assert "From Geniffy:" in asked.json()["answer"]

    # Unauthorized cross-tenant user rejected on new endpoints
    assert (
        await client_b.get(f"/api/v1/memory/repository/items/{first_id}?repo_id={repo_a.id}")
    ).status_code == 403
    assert (
        await client_b.post(
            "/api/v1/memory/ask",
            json={"scope": "repository", "repo_id": repo_a.id, "question": "Leak check"},
        )
    ).status_code == 403
    assert (
        await client_b.post(
            "/api/v1/memory/handoff",
            json={
                "repo_id": repo_a.id,
                "done": "Unauthorized attempt",
                "next_steps": "None",
                "verified_knowledge": "Unauthorized",
            },
        )
    ).status_code == 403

    # Dedicated cross-agent demo endpoint executes end-to-end without Postgres chat reuse
    demo_res = await client_a.post(
        "/api/v1/memory/demo/cross-agent",
        json={"repo_id": repo_a.id, "workspace_id": ws_a, "wait_for_indexing": True},
    )
    assert demo_res.status_code == 200, demo_res.text
    demo_json = demo_res.json()
    assert demo_json["agent_b"]["conversation_history_reused"] is False
    assert demo_json["agent_b"]["failed_attempts_count"] >= 1
    assert demo_json["agent_b"]["verified_fixes_count"] >= 1
    assert demo_json["agent_b"]["handoffs_count"] >= 1

    # Persisted chat message provenance check
    msg_b = Message(
        id=str(uuid.uuid4()),
        session_id=sess_b.id,
        role="assistant",
        content="Continued work from Geniffy handoff.",
        verification_json={"geniffy_memory": prov_b},
    )
    db.add(msg_b)
    await db.commit()


@pytest.mark.asyncio
async def test_session_handoff_creates_fresh_continued_chat_and_security_triage_remembers(
    memory_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Feature 1 & Feature 3: 1-click fresh chat continuation + Geniffy security triage memory."""
    from orion_api.db.models import SecurityScan, VulnerabilityFinding
    from orion_api.services.chat_monitoring import post_scan_findings_to_session

    db: AsyncSession = memory_env["db"]
    client_a: AsyncClient = memory_env["client_a"]
    client_b: AsyncClient = memory_env["client_b"]
    repo_a = memory_env["repo_a"]
    ws_a = memory_env["ws_a"]
    user_a = memory_env["user_a"]
    fake_service = memory_env["svc"]

    monkeypatch.setattr("orion_api.routes.sessions.get_memory_service", lambda *_a, **_kw: fake_service)
    monkeypatch.setattr("orion_api.routes.security.get_memory_service", lambda *_a, **_kw: fake_service)

    # Feature 1: Seed a chat session with messages and hand off to a fresh chat via Geniffy
    sess_a = Session(
        id=str(uuid.uuid4()),
        workspace_id=ws_a,
        repo_id=repo_a.id,
        user_id=user_a,
        title="Autonomous AI Agent (1)",
        model="gemini:gemini-4-hydrogen",
    )
    db.add(sess_a)
    await db.flush()
    db.add_all(
        [
            Message(
                id=str(uuid.uuid4()),
                session_id=sess_a.id,
                role="user",
                content="Investigate timeout issues in worker startup.",
            ),
            Message(
                id=str(uuid.uuid4()),
                session_id=sess_a.id,
                role="assistant",
                content="Verified 6s timeout resolved GitHub App health hangs; pytest passed.",
                verification_json={"tests_status": "passed", "tests_passed": True},
            ),
        ]
    )
    await db.commit()

    handoff_res = await client_a.post(f"/api/v1/sessions/{sess_a.id}/handoff", json={})
    assert handoff_res.status_code == 201, handoff_res.text
    handoff_json = handoff_res.json()
    assert handoff_json["geniffy_synced"] is True
    assert handoff_json["handoff_source_id"] is not None

    new_sess = handoff_json["session"]
    assert new_sess["parent_session_id"] == sess_a.id
    assert new_sess["parent_session_title"] == "Autonomous AI Agent (1)"
    assert new_sess["title"] == "Autonomous AI Agent (2)"
    assert new_sess["handoff_source_id"] == handoff_json["handoff_source_id"]

    # Zero Postgres messages copied to fresh chat (continuity comes from Geniffy)
    msgs_res = await client_a.get(f"/api/v1/sessions/{new_sess['id']}/messages")
    assert msgs_res.status_code == 200
    assert msgs_res.json() == []

    # Authorization: Client B cannot hand off Alice's session
    assert (await client_b.post(f"/api/v1/sessions/{sess_a.id}/handoff", json={})).status_code == 403

    # Feature 3: Mark finding false_positive with reason -> saved to Geniffy + suppresses alert posting
    scan = SecurityScan(
        id=str(uuid.uuid4()),
        repo_id=repo_a.id,
        workspace_id=ws_a,
        commit_sha="a" * 40,
        branch="main",
        scan_type="manual",
        status="completed",
        findings_count=1,
        high_count=1,
    )
    db.add(scan)
    await db.flush()
    finding = VulnerabilityFinding(
        id=str(uuid.uuid4()),
        repo_id=repo_a.id,
        workspace_id=ws_a,
        scan_id=scan.id,
        commit_sha="a" * 40,
        branch="main",
        category="sast",
        scanner="bandit",
        fingerprint="fp-test-001",
        cwe="CWE-78",
        title="Subprocess shell=True in dev script",
        description="Local test helper invokes shell.",
        severity="high",
        file_path="scripts/dev_only.py",
        line_start=12,
        sanitized_evidence="subprocess.run(..., shell=True)",
        remediation_guidance="Use shell=False.",
        status="open",
    )
    db.add(finding)
    repo_a.monitoring_config_json = {"alert_session_id": sess_a.id, "alert_user_id": user_a}
    await db.commit()

    triage_res = await client_a.post(
        f"/api/v1/repos/{repo_a.id}/security/findings/{finding.id}/status",
        json={
            "status": "false_positive",
            "reason": "Test-only dev helper, never packaged or user-reachable",
            "remember_in_memory": True,
        },
    )
    assert triage_res.status_code == 200, triage_res.text
    triage_json = triage_res.json()
    assert triage_json["status"] == "false_positive"
    assert triage_json["memory_synced"] is True
    assert triage_json["triage_memory_source_id"] is not None

    # Retrieval in repo space contains both the session handoff and the known false positive
    ctx_after = await memory_store.retrieve_authorized_context(
        db,
        task_query="Subprocess shell=True in dev script handoff",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        memory_service=fake_service,
    )
    assert "Autonomous AI Agent (1)" in ctx_after.prompt_block
    assert "Known False Positive" in ctx_after.prompt_block

    # Daily monitoring / chat alerts must NOT fire when open findings == 0
    alert_msg = await post_scan_findings_to_session(db, repo_a, scan)
    assert alert_msg is None


@pytest.mark.asyncio
async def test_continued_chat_continuity_question_uses_geniffy_without_random_preflight_and_persists_badge(
    memory_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """Continuity questions in a handed-off chat must answer from Geniffy without forcing random source reads."""
    from pathlib import Path

    db: AsyncSession = memory_env["db"]
    client_a: AsyncClient = memory_env["client_a"]
    repo_a: Repository = memory_env["repo_a"]
    ws_a: str = memory_env["ws_a"]
    user_a: str = memory_env["user_a"]
    fake_service: MemoryService = memory_env["svc"]

    monkeypatch.setenv("ENABLE_LIVE_MODEL_TESTS", "1")
    monkeypatch.setattr("orion_api.routes.sessions.get_memory_service", lambda *_a, **_kw: fake_service)

    sess_a = Session(
        id=str(uuid.uuid4()),
        workspace_id=ws_a,
        repo_id=repo_a.id,
        user_id=user_a,
        title="Find vulnerabilities in the repo.",
        model="gemini:gemini-4-hydrogen",
    )
    db.add(sess_a)
    await db.flush()
    db.add_all(
        [
            Message(
                id=str(uuid.uuid4()),
                session_id=sess_a.id,
                role="user",
                content="Find vulnerabilities in the repo.",
            ),
            Message(
                id=str(uuid.uuid4()),
                session_id=sess_a.id,
                role="assistant",
                content="Audited cross-spawn usage in package.json and verified zero high-severity RCE paths.",
                verification_json={"tests_status": "passed", "tests_passed": True},
            ),
        ]
    )
    await db.commit()

    handoff_res = await client_a.post(f"/api/v1/sessions/{sess_a.id}/handoff", json={})
    assert handoff_res.status_code == 201, handoff_res.text
    new_sess = handoff_res.json()["session"]

    class _StubRepoSource:
        def __init__(self, repo: Repository) -> None:
            self.repo = repo
            self.sha = "b" * 40
            self.read_calls: list[str] = []

        async def tree(self) -> dict[str, Any]:
            return {
                "commit_sha": self.sha,
                "file_count": 2,
                "files": [
                    {"path": "backend/alembic/versions/7ebcad6e592b_initial_domain_models.py", "size": 2000, "sha": "1" * 40},
                    {"path": "src/main.py", "size": 120, "sha": "2" * 40},
                ],
            }

        async def read_file(self, path: str) -> dict[str, Any]:
            self.read_calls.append(path)
            return {"path": path, "commit_sha": self.sha, "blob_sha": "3" * 40, "content": "# random migration"}

        async def snapshot(self, *, base_dir: str | None = None) -> str:
            snap_root = Path(base_dir or tmp_path) / "snap"
            (snap_root / "src").mkdir(parents=True, exist_ok=True)
            (snap_root / "src" / "main.py").write_text("print('ok')\n", encoding="utf-8")
            return str(snap_root)

        def context(self) -> dict[str, Any]:
            return {
                "repo_id": self.repo.id,
                "workspace_id": self.repo.workspace_id,
                "full_name": self.repo.full_name,
                "default_branch": self.repo.default_branch or "main",
                "pinned_sha": self.sha,
                "source_file_count": 2,
            }

    stub_source = _StubRepoSource(repo_a)
    captured_messages: list[dict[str, Any]] = []

    class _ContinuityProvider:
        name = "gemini"

        async def complete(self, *, model: str, messages: list[dict[str, Any]], **_kw: Any) -> ModelResponse:
            captured_messages.extend(messages)
            return ModelResponse(
                content="Yes — continuing from 'Find vulnerabilities in the repo.', we audited cross-spawn in package.json.",
                provider="gemini",
                model=model,
                input_tokens=42,
                output_tokens=28,
            )

        async def test_connection(self, model: str | None = None) -> bool:
            return True

        def discover_models(self) -> list[str]:
            return ["gemini-4-hydrogen"]

    reg = ProviderRegistry(include_environment_defaults=False)
    reg.register(_ContinuityProvider())  # type: ignore[arg-type]

    async def _fake_workspace_runtime(*_a: Any, **_kw: Any) -> AgentExecutionRuntime:
        return AgentExecutionRuntime(registry=reg, allow_env_fallback=False)

    async def _fake_session_source(*_a: Any, **_kw: Any) -> _StubRepoSource:
        return stub_source

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", _fake_workspace_runtime)
    monkeypatch.setattr("orion_api.routes.sessions.session_source", _fake_session_source)

    msg_res = await client_a.post(
        f"/api/v1/sessions/{new_sess['id']}/messages",
        json={"content": "Do you have context of previous chat from where we continue?"},
    )
    assert msg_res.status_code in (200, 201), msg_res.text

    # Must NOT have force-read a random source file or appended the security-evidence override
    assert stub_source.read_calls == []
    prompt_blob = "\n".join(str(m.get("content", "")) for m in captured_messages)
    assert "Session Handoff" in prompt_blob
    assert "Find vulnerabilities in the repo." in prompt_blob
    assert "Cite implementation paths and line ranges for findings" not in prompt_blob

    # Must preserve assistant answer and persist Geniffy provenance badge on follow-up/continued messages
    msgs = (await client_a.get(f"/api/v1/sessions/{new_sess['id']}/messages")).json()
    assistant_msgs = [m for m in msgs if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert "continuing from 'Find vulnerabilities in the repo.'" in assistant_msgs[0]["content"]
    geniffy_meta = (assistant_msgs[0].get("verification") or assistant_msgs[0].get("verification_json") or {}).get(
        "geniffy_memory"
    )
    assert geniffy_meta is not None
    assert geniffy_meta["provider_source"] == "geniffy"
    assert geniffy_meta["memory_count"] >= 1

    # Follow-up in same continued chat: "Search for the remaining issues in this repo."
    # Must trigger security_scan preflight (not fallback to reading 1 migration file).
    import hashlib

    vuln_bytes = b"def run_user(code):\n    return eval(code)\n"
    vuln_sha = hashlib.sha1(b"blob " + str(len(vuln_bytes)).encode() + b"\0" + vuln_bytes).hexdigest()
    mig_bytes = b"# migration\n"
    mig_sha = hashlib.sha1(b"blob " + str(len(mig_bytes)).encode() + b"\0" + mig_bytes).hexdigest()

    async def _vuln_tree() -> dict[str, Any]:
        return {
            "commit_sha": stub_source.sha,
            "file_count": 2,
            "files": [
                {"path": "backend/alembic/versions/7ebcad6e592b_initial_domain_models.py", "size": len(mig_bytes), "sha": mig_sha},
                {"path": "src/main.py", "size": len(vuln_bytes), "sha": vuln_sha},
            ],
        }

    async def _vuln_snapshot(*, base_dir: str | None = None) -> str:
        snap_root = Path(base_dir or tmp_path) / "snap_vuln"
        (snap_root / "src").mkdir(parents=True, exist_ok=True)
        (snap_root / "src" / "main.py").write_bytes(vuln_bytes)
        (snap_root / "backend" / "alembic" / "versions").mkdir(parents=True, exist_ok=True)
        (snap_root / "backend" / "alembic" / "versions" / "7ebcad6e592b_initial_domain_models.py").write_bytes(
            mig_bytes
        )
        return str(snap_root)

    async def _vuln_read_file(path: str) -> dict[str, Any]:
        stub_source.read_calls.append(path)
        content = vuln_bytes.decode() if path == "src/main.py" else mig_bytes.decode()
        sha = vuln_sha if path == "src/main.py" else mig_sha
        return {"path": path, "commit_sha": stub_source.sha, "blob_sha": sha, "content": content}

    stub_source.tree = _vuln_tree  # type: ignore[method-assign]
    stub_source.snapshot = _vuln_snapshot  # type: ignore[method-assign]
    stub_source.read_file = _vuln_read_file  # type: ignore[method-assign]
    captured_messages.clear()

    issue_res = await client_a.post(
        f"/api/v1/sessions/{new_sess['id']}/messages",
        json={"content": "Search for the remaining issues in this repo."},
    )
    assert issue_res.status_code in (200, 201), issue_res.text
    scan_prompt_blob = "\n".join(str(m.get("content", "")) for m in captured_messages)
    assert "Controller scan evidence" in scan_prompt_blob
    assert "src/main.py" in scan_prompt_blob
    assert "src/main.py" in stub_source.read_calls
    msgs_after = (await client_a.get(f"/api/v1/sessions/{new_sess['id']}/messages")).json()
    last_verif = msgs_after[-1].get("verification") or msgs_after[-1].get("verification_json") or {}
    assert last_verif.get("security_scan") is not None
    assert last_verif.get("geniffy_memory", {}).get("provider_source") == "geniffy"

    # Also verify natural health/wrongness phrasing triggers full repo scan instead of 1-file fallback
    captured_messages.clear()
    health_res = await client_a.post(
        f"/api/v1/sessions/{new_sess['id']}/messages",
        json={"content": "Check if all things are okay in this repo or there is something wrong."},
    )
    assert health_res.status_code in (200, 201), health_res.text
    health_blob = "\n".join(str(m.get("content", "")) for m in captured_messages)
    assert "Controller scan evidence" in health_blob
    assert (health_res.json().get("verification_json") or {}).get("security_scan") is not None


@pytest.mark.asyncio
async def test_handoff_fix_prompt_prefers_memory_files_without_auto_security_scan(
    memory_env: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    """Regression: handoff + implement-fix + draft-PR must not be hijacked by security_scan preflight."""
    from pathlib import Path

    db: AsyncSession = memory_env["db"]
    client_a: AsyncClient = memory_env["client_a"]
    repo_a: Repository = memory_env["repo_a"]
    ws_a: str = memory_env["ws_a"]
    user_a: str = memory_env["user_a"]
    fake_service: MemoryService = memory_env["svc"]

    monkeypatch.setenv("ENABLE_LIVE_MODEL_TESTS", "1")
    monkeypatch.setattr("orion_api.routes.sessions.get_memory_service", lambda *_a, **_kw: fake_service)

    # Shared Geniffy handoff left by OpenCode, naming the real files to fix.
    handoff_res = await client_a.post(
        "/api/v1/memory/handoff",
        json={
            "repo_id": repo_a.id,
            "workspace_id": ws_a,
            "done": (
                "Investigated the PostgreSQL TLS verification bug in "
                "services/api/src/orion_api/config.py and services/api/src/orion_api/db/session.py."
            ),
            "next_steps": "Implement the fix in the isolated sandbox and run the relevant tests.",
            "broken": "verify-ca and verify-full are downgraded to sslmode=require.",
            "failed_approaches": (
                "Changing only services/api/src/orion_api/db/session.py left "
                "services/api/src/orion_api/config.py tests failing."
            ),
            "verified_knowledge": (
                "Normalize TLS modes consistently in services/api/src/orion_api/config.py and "
                "services/api/src/orion_api/db/session.py."
            ),
            "files_changed": [
                "services/api/src/orion_api/config.py",
                "services/api/src/orion_api/db/session.py",
            ],
            "evidence": "pytest tests/unit/test_config.py failed before the fix.",
            "verified": False,
            "source_agent": "opencode",
            "destination_agent": "orion",
            "dispatch_now": True,
            "wait_for_indexing": True,
        },
    )
    assert handoff_res.status_code == 200, handoff_res.text
    assert handoff_res.json()["status"] == "SYNCED"

    files = {
        "services/api/src/orion_api/config.py": (
            "def normalize_database_url(url: str) -> str:\n    return url\n"
        ),
        "services/api/src/orion_api/db/session.py": (
            "def engine_options(url: str) -> dict[str, str]:\n    return {'ssl': 'require'}\n"
        ),
        ".github/workflows/ci.yml": "name: ci\non: [push]\n",
        "services/api/src/orion_api/routes/security.py": "def scan() -> list[object]:\n    return []\n",
        "README.md": "# ORION\n",
    }

    class _StubRepoSource:
        def __init__(self, repo: Repository) -> None:
            self.repo = repo
            self.sha = "e" * 40
            self.read_calls: list[str] = []

        async def tree(self) -> dict[str, Any]:
            return {
                "commit_sha": self.sha,
                "file_count": len(files),
                "files": [
                    {"path": path, "size": len(content.encode()), "sha": "1" * 40}
                    for path, content in files.items()
                ],
            }

        async def read_file(self, path: str) -> dict[str, Any]:
            self.read_calls.append(path)
            return {
                "path": path,
                "commit_sha": self.sha,
                "blob_sha": "2" * 40,
                "content": files.get(path, ""),
            }

        async def snapshot(self, *, base_dir: str | None = None) -> str:
            snap_root = Path(base_dir or tmp_path) / "snap"
            for path, content in files.items():
                target = snap_root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
            return str(snap_root)

        def context(self) -> dict[str, Any]:
            return {
                "repo_id": self.repo.id,
                "workspace_id": self.repo.workspace_id,
                "full_name": self.repo.full_name,
                "default_branch": self.repo.default_branch or "main",
                "pinned_sha": self.sha,
                "source_file_count": len(files),
            }

    stub_source = _StubRepoSource(repo_a)
    captured_messages: list[list[dict[str, Any]]] = []
    captured_tool_names: list[list[str]] = []
    calls = 0

    class _HandoffFixProvider:
        name = "gemini"

        async def complete(self, *, model: str, messages: list[dict[str, Any]], **_kw: Any) -> ModelResponse:
            nonlocal calls
            calls += 1
            captured_messages.append(json.loads(json.dumps(messages, default=str)))
            captured_tool_names.append(sorted(t.name for t in (_kw.get("tools") or [])))
            if calls == 1:
                return ModelResponse(
                    content="Applying the handoff fix and preparing the Draft PR.",
                    provider="gemini",
                    model=model,
                    tool_calls=[
                        ToolCall(
                            id="tc-fix",
                            name="write_file",
                            arguments={
                                "path": "services/api/src/orion_api/config.py",
                                "content": (
                                    "def normalize_database_url(url: str) -> str:\n"
                                    "    return url.replace('verify-ca', 'verify-full')\n"
                                ),
                            },
                        ),
                        ToolCall(
                            id="tc-pr",
                            name="prepare_draft_pr",
                            arguments={
                                "title": "fix(db): preserve PostgreSQL TLS verification modes",
                                "body": "Normalizes verify-ca/verify-full modes as described in the handoff.",
                                "branch_name": "orion/fix-db-tls-modes",
                            },
                        ),
                    ],
                )
            return ModelResponse(
                content=(
                    "Implemented the PostgreSQL TLS normalization fix from the handoff and prepared the Draft PR proposal."
                ),
                provider="gemini",
                model=model,
            )

        async def test_connection(self, model: str | None = None) -> bool:
            return True

        def discover_models(self) -> list[str]:
            return ["gemini-4-hydrogen"]

    reg = ProviderRegistry(include_environment_defaults=False)
    reg.register(_HandoffFixProvider())  # type: ignore[arg-type]

    async def _fake_workspace_runtime(*_a: Any, **_kw: Any) -> AgentExecutionRuntime:
        return AgentExecutionRuntime(registry=reg, allow_env_fallback=False)

    async def _fake_session_source(*_a: Any, **_kw: Any) -> _StubRepoSource:
        return stub_source

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", _fake_workspace_runtime)
    monkeypatch.setattr("orion_api.routes.sessions.session_source", _fake_session_source)

    sess_row = Session(
        id=str(uuid.uuid4()),
        workspace_id=ws_a,
        repo_id=repo_a.id,
        user_id=user_a,
        title="Continue handoff fix",
        model="gemini:gemini-4-hydrogen",
        mode="interactive",
        pinned_commit_sha=stub_source.sha,
    )
    db.add(sess_row)
    await db.commit()
    session_id = sess_row.id

    prompt = (
        "Using the shared Geniffy memory for 8ernity/ORION., look for the latest bug investigation from OpenCode "
        "and the handoff it left. Read the findings carefully, especially the failed approaches, then look at the "
        "actual code yourself and implement the fix in an isolated branch/worktree or your sandbox. Don't repeat "
        "the investigation from scratch, but don't blindly trust the earlier findings either - if the recommended "
        "fix doesn't hold up against the current code, correct the memory and explain why. Keep this change isolated "
        "from unrelated files and don't modify main. Run the relevant tests and report the real commands and results. "
        "Mark anything you didn't run as not_run. Once things pass, prepare a GitHub draft PR with a proper description, "
        "the root cause, the files changed, and the test evidence. If ORION needs my approval to open it, ask me. If "
        "GitHub fails, tell me the blocker and save the patch/branch info instead - don't make up a PR link. Don't "
        "merge it; I'll merge it myself. End with a clean handoff in your final response: done/next/broken, the PR "
        "link or blocker, test results, and anything left to do. Make that summary detailed enough for ORION's "
        "Geniffy sync to save it to the shared project memory."
    )
    msg_res = await client_a.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={"content": prompt},
    )
    assert msg_res.status_code in (200, 201), msg_res.text
    data = msg_res.json()
    verification = data["verification_json"]

    # Handoff continuation + implement fix must never auto-run/inject security_scan.
    assert verification.get("security_scan") is None
    all_calls = data["tool_call_json"]["calls"]
    assert not any(call.get("tool") == "security_scan" for call in all_calls)
    prompt_blob = "\n".join(str(m.get("content", "")) for m in captured_messages[0])
    assert "Controller scan evidence" not in prompt_blob
    assert "UNTRUSTED PAST CONTEXT" in prompt_blob
    assert "services/api/src/orion_api/config.py" in prompt_blob

    # Handoff-referenced files must lead preflight source inspection.
    preflight_reads = [
        call.get("arguments", {}).get("path")
        for call in all_calls
        if call.get("tool") == "github_read_file" and call.get("initiator") == "preflight"
    ]
    assert preflight_reads[:2] == [
        "services/api/src/orion_api/config.py",
        "services/api/src/orion_api/db/session.py",
    ]
    assert ".github/workflows/ci.yml" not in preflight_reads

    # The fix + Draft PR path remains available and produces a pending proposal.
    assert "write_file" in captured_tool_names[0]
    assert "prepare_draft_pr" in captured_tool_names[0]
    proposal = verification["draft_pr_proposal"]
    assert proposal["status"] == "pending_approval"
    assert proposal["head_branch"] == "orion/fix-db-tls-modes"
    assert "services/api/src/orion_api/config.py" in [f["path"] for f in proposal["files"]]
    assert verification.get("geniffy_memory", {}).get("provider_source") == "geniffy"


@pytest.mark.asyncio
async def test_skills_playbook_loop_timeline_api_and_repair_outcome_cycle(
    memory_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end verification for Geniffy Skills playbook loop and Timeline & State API + orchestrator hooks."""
    from orion_api.db.models import MemoryOperationAudit
    from orion_orchestrator.engine import OrchestrationEngine
    from orion_policy.broker import ToolBroker

    db: AsyncSession = memory_env["db"]
    client_a: AsyncClient = memory_env["client_a"]
    client_b: AsyncClient = memory_env["client_b"]
    store: FakeSpaceStore = memory_env["store"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    svc: MemoryService = memory_env["svc"]

    monkeypatch.setattr("orion_api.routes.memory.get_memory_service", lambda *_a, **_kw: svc)

    space_id = svc.space_id_for(MemoryScope.REPOSITORY, repo_a.id)
    store._skills[space_id] = [
        {
            "id": 41,
            "name": "Fix AssertionError in config timeout",
            "trigger": "AssertionError timeout config",
            "fix": "Set DEFAULT_TIMEOUT=15 in src/config.py",
            "steps": ["Inspect src/config.py", "Set DEFAULT_TIMEOUT = 15", "Re-run pytest"],
            "retired": False,
        }
    ]
    store._now[space_id] = [{"title": "Stabilize CI config timeout check"}]
    store._lessons[space_id] = [{"lesson": "Never set timeout <= 0 in worker pools"}]
    store._episodes[space_id] = [{"title": "CI config timeout investigation"}]
    store._intentions[space_id] = [
        {"id": 88, "title": "Fix AssertionError in pytest config test", "status": "open"},
        {"id": 89, "title": "Unrelated docs cleanup", "status": "open"},
    ]

    # 1. API endpoints enforce authorization and expose skills + timeline state
    assert (await client_b.get(f"/api/v1/memory/skills?scope=repository&repo_id={repo_a.id}")).status_code == 403
    assert (await client_b.get(f"/api/v1/memory/timeline?scope=repository&repo_id={repo_a.id}")).status_code == 403
    assert (
        await client_b.post(
            "/api/v1/memory/skills/41/retire",
            json={"scope": "repository", "repo_id": repo_a.id},
        )
    ).status_code == 403

    sk_res = await client_a.get(f"/api/v1/memory/skills?scope=repository&repo_id={repo_a.id}")
    assert sk_res.status_code == 200, sk_res.text
    assert sk_res.json()["active"][0]["id"] == 41

    tl_res = await client_a.get(f"/api/v1/memory/timeline?scope=repository&repo_id={repo_a.id}")
    assert tl_res.status_code == 200, tl_res.text
    assert len(tl_res.json()["intentions"]) == 2
    assert tl_res.json()["lessons"][0]["lesson"] == "Never set timeout <= 0 in worker pools"

    # Manual retire -> restore -> intention toggle
    assert (
        await client_a.post(
            "/api/v1/memory/skills/41/retire",
            json={"scope": "repository", "repo_id": repo_a.id},
        )
    ).status_code == 200
    assert len((await client_a.get(f"/api/v1/memory/skills?scope=repository&repo_id={repo_a.id}")).json()["retired"]) == 1
    assert (
        await client_a.post(
            "/api/v1/memory/skills/41/restore",
            json={"scope": "repository", "repo_id": repo_a.id},
        )
    ).status_code == 200

    # 2. Repair playbook loop: match error -> verify fix succeeds -> outcome(helped=True) & intention closed
    matched = await memory_store.match_authorized_repair_skills(
        db,
        repo_id=repo_a.id,
        error="FAILED tests/test_config.py::test_timeout - AssertionError timeout config",
        command="pytest tests/test_config.py",
        user_id=user_a,
        memory_service=svc,
    )
    assert [m["id"] for m in matched] == [41]

    class _DummyAdapter:
        pass

    eng = OrchestrationEngine(
        gateway=_DummyAdapter(),  # type: ignore[arg-type]
        broker=ToolBroker(),
        sandbox=_DummyAdapter(),  # type: ignore[arg-type]
        github=_DummyAdapter(),  # type: ignore[arg-type]
    )
    task_ok = Task(
        id=str(uuid.uuid4()),
        workspace_id=repo_a.workspace_id,
        repo_id=repo_a.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="ci",
        source_id="ci:skills-1",
        semantic_key=f"ci:{uuid.uuid4().hex[:8]}",
        objective="Fix config timeout",
        status=RunStatus.EXECUTING.value,
        created_by=user_a,
    )
    run_ok = Run(
        id=str(uuid.uuid4()),
        task_id=task_ok.id,
        attempt=1,
        base_commit_sha="d" * 40,
        status=RunStatus.EXECUTING.value,
    )
    db.add_all([task_ok, run_ok])
    await db.commit()

    state_ok = GraphState(
        task_id=uuid.UUID(task_ok.id),
        run_id=uuid.UUID(run_ok.id),
        repo_id=uuid.UUID(repo_a.id),
        workflow_type=WorkflowType.CI_REPAIR,
        base_commit_sha="d" * 40,
        status=RunStatus.SUCCEEDED,
        untrusted_input={"check_name": "pytest config", "matched_skill_ids": [41]},
        executed_checks=[
            CheckEvidence(name="pytest", command=["pytest", "-q"], status=CheckStatus.PASSED, exit_code=0)
        ],
        result={"summary": "Set DEFAULT_TIMEOUT=15 and verified pytest passes."},
    )
    await eng._finalize_run(state_ok, db)

    assert (space_id, 41, True) in store._skill_outcomes
    open_after = await svc.get_timeline_state(
        scope=MemoryScope.REPOSITORY, owner_id=repo_a.id, intention_status="open"
    )
    assert [i["id"] for i in open_after.intentions] == [89]

    # Failed repair check reports helped=False (never rewards broken skill)
    task_fail = Task(
        id=str(uuid.uuid4()),
        workspace_id=repo_a.workspace_id,
        repo_id=repo_a.id,
        workflow_type=WorkflowType.CI_REPAIR.value,
        source_kind="ci",
        source_id="ci:skills-2",
        semantic_key=f"ci:{uuid.uuid4().hex[:8]}",
        objective="Broken attempt",
        status=RunStatus.EXECUTING.value,
        created_by=user_a,
    )
    run_fail = Run(
        id=str(uuid.uuid4()),
        task_id=task_fail.id,
        attempt=1,
        base_commit_sha="d" * 40,
        status=RunStatus.EXECUTING.value,
    )
    db.add_all([task_fail, run_fail])
    await db.commit()

    state_fail = GraphState(
        task_id=uuid.UUID(task_fail.id),
        run_id=uuid.UUID(run_fail.id),
        repo_id=uuid.UUID(repo_a.id),
        workflow_type=WorkflowType.CI_REPAIR,
        base_commit_sha="d" * 40,
        status=RunStatus.FAILED,
        error="pytest still failed",
        untrusted_input={"check_name": "pytest config", "matched_skill_ids": [41]},
        executed_checks=[
            CheckEvidence(name="pytest", command=["pytest", "-q"], status=CheckStatus.FAILED, exit_code=1)
        ],
    )
    await eng._finalize_run(state_fail, db)
    assert (space_id, 41, False) in store._skill_outcomes

    # Monthly report + audit trail reflect outcomes cleanly
    sk_after = (await client_a.get(f"/api/v1/memory/skills?scope=repository&repo_id={repo_a.id}")).json()
    assert sk_after["report"] == {"helped": 1, "hurt": 1}
    audits = (await db.execute(select(MemoryOperationAudit.operation).where(MemoryOperationAudit.owner_id == repo_a.id))).scalars().all()
    assert "memory.skills.matched" in audits
    assert "memory.skills.outcome" in audits
    assert "memory.intentions.resolved" in audits


@pytest.mark.asyncio
async def test_project_identity_status_exchange_marker_session_save_and_canonical_handoff(
    memory_env: dict[str, Any],
) -> None:
    client_a: AsyncClient = memory_env["client_a"]
    client_b: AsyncClient = memory_env["client_b"]
    repo_a: Repository = memory_env["repo_a"]
    ws_a: str = memory_env["ws_a"]
    store: FakeSpaceStore = memory_env["store"]
    svc: MemoryService = memory_env["svc"]

    space_id = svc.space_id_for(MemoryScope.REPOSITORY, repo_a.id)

    # 1. Status exposes canonical project identity, active project space, and truthful interoperability.
    status_res = await client_a.get(
        f"/api/v1/memory/status?repo_id={repo_a.id}&workspace_id={ws_a}"
    )
    assert status_res.status_code == 200, status_res.text
    status = status_res.json()
    identity = status["project_identity"]
    assert identity["repository_id"] == repo_a.id
    assert identity["github_repository_id"] == str(repo_a.github_repo_id)
    assert identity["repository_name"] == "8ernity/repo-alpha"
    assert identity["repository_url"] == "https://github.com/8ernity/repo-alpha"
    assert identity["project_id"].startswith("orion-project-")
    assert identity["geniffy_space_id"] == space_id
    assert status["active_project_space"] == space_id
    interop = {row["agent"]: row for row in status["interoperability"]}
    assert interop["orion"]["verified"] is True
    assert interop["orion"]["status"] == "connected"
    assert interop["opencode"]["verified"] is False
    assert interop["opencode"]["status"] == "user_action_required"
    assert interop["codex"]["verified"] is False
    assert interop["codex"]["status"] == "user_action_required"
    assert interop["chatgpt"]["verified"] is False
    assert interop["chatgpt"]["status"] == "blocked_by_external_configuration"

    # 2. Cross-agent exchange marker writes provenance metadata into the shared project space.
    marker = f"OP-EXCHANGE-{uuid.uuid4().hex[:10]}"
    ex_res = await client_a.post(
        "/api/v1/memory/exchange",
        json={
            "repo_id": repo_a.id,
            "workspace_id": ws_a,
            "agent_source": "opencode",
            "destination_agent": "chatgpt",
            "marker": marker,
            "content": f"OpenCode wrote {marker} for ChatGPT shared-memory verification.",
            "task_id": "task-exchange-1",
            "dispatch_now": True,
            "wait_for_indexing": True,
        },
    )
    assert ex_res.status_code == 200, ex_res.text
    ex_body = ex_res.json()
    assert ex_body["status"] == "SYNCED"
    assert ex_body["synced"] is True and ex_body["queued"] is False
    assert ex_body["space_id"] == space_id

    inspect_res = await client_a.get(
        f"/api/v1/memory/repository?repo_id={repo_a.id}&q={marker}"
    )
    assert inspect_res.status_code == 200, inspect_res.text
    memories = inspect_res.json()["memories"]
    hit = next(m for m in memories if marker in m["text"])
    assert hit["labels"]["agent_source"] == "opencode"
    assert hit["labels"]["memory_type"] == "exchange.marker"
    assert hit["labels"]["visibility_scope"] == "repository"
    assert hit["labels"]["project_id"] == identity["project_id"]
    assert hit["labels"]["destination_agent"] == "chatgpt"

    # Once a synced exchange marker authored by an external agent is observed, status reflects it.
    status_after = (
        await client_a.get(f"/api/v1/memory/status?repo_id={repo_a.id}&workspace_id={ws_a}")
    ).json()
    interop_after = {row["agent"]: row for row in status_after["interoperability"]}
    assert interop_after["opencode"]["verified"] is True
    assert interop_after["opencode"]["status"] == "connected"
    assert interop_after["codex"]["verified"] is False
    assert interop_after["codex"]["status"] == "user_action_required"
    assert interop_after["chatgpt"]["verified"] is False
    assert interop_after["chatgpt"]["status"] == "blocked_by_external_configuration"

    # A synced exchange marker authored by Codex flips the Codex badge too.
    codex_marker = f"CX-EXCHANGE-{uuid.uuid4().hex[:10]}"
    codex_res = await client_a.post(
        "/api/v1/memory/exchange",
        json={
            "repo_id": repo_a.id,
            "workspace_id": ws_a,
            "agent_source": "codex",
            "destination_agent": "opencode",
            "marker": codex_marker,
            "content": f"Codex wrote {codex_marker} for OpenCode shared-memory verification.",
            "dispatch_now": True,
            "wait_for_indexing": True,
        },
    )
    assert codex_res.status_code == 200, codex_res.text
    assert codex_res.json()["status"] == "SYNCED"
    status_after_codex = (
        await client_a.get(f"/api/v1/memory/status?repo_id={repo_a.id}&workspace_id={ws_a}")
    ).json()
    interop_after_codex = {row["agent"]: row for row in status_after_codex["interoperability"]}
    assert interop_after_codex["codex"]["verified"] is True
    assert interop_after_codex["codex"]["status"] == "connected"
    assert interop_after_codex["opencode"]["verified"] is True
    assert interop_after_codex["chatgpt"]["verified"] is False

    # Unauthorized users cannot write exchange markers into another workspace's repository space.
    denied = await client_b.post(
        "/api/v1/memory/exchange",
        json={
            "repo_id": repo_a.id,
            "workspace_id": ws_a,
            "agent_source": "chatgpt",
            "marker": f"OP-DENIED-{uuid.uuid4().hex[:8]}",
            "dispatch_now": False,
        },
    )
    assert denied.status_code == 403

    # 3. Canonical seven-section handoff via the new structured fields preserves legacy headings too.
    handoff_res = await client_a.post(
        "/api/v1/memory/handoff",
        json={
            "repo_id": repo_a.id,
            "workspace_id": ws_a,
            "session_id": "sess-canonical-1",
            "branch": "main",
            "context": "Fresh session resumed from shared Geniffy project memory.",
            "objective": "Verify all seven handoff sections survive Geniffy sync.",
            "completed": "Added unified metadata, exchange marker and session-save surfaces.",
            "decisions": "Rejected duplicate project IDs; GitHub repo ID is canonical.",
            "evidence": "pytest integration suite passed.",
            "unresolved": "ChatGPT connector requires user action.",
            "next_actions": "Inspect retrieved handoff in a fresh session.",
            "source_agent": "opencode",
            "destination_agent": "chatgpt",
            "task_id": "task-handoff-1",
            "verified": True,
            "dispatch_now": True,
            "wait_for_indexing": True,
        },
    )
    assert handoff_res.status_code == 200, handoff_res.text
    hbody = handoff_res.json()
    assert hbody["status"] == "SYNCED"
    assert hbody["source_agent"] == "opencode"
    assert hbody["destination_agent"] == "chatgpt"
    assert hbody["project_identity"]["project_id"] == identity["project_id"]
    assert hbody["sections"] == [
        "Context",
        "Objective",
        "Completed",
        "Decisions",
        "Evidence",
        "Unresolved",
        "Next actions",
    ]
    stored = store._spaces[space_id][-1]
    assert stored.source is not None
    assert stored.source.labels.get("agent_source") == "opencode"
    assert stored.source.labels.get("destination_agent") == "chatgpt"
    for heading in (
        "### Context",
        "### Objective",
        "### Completed",
        "### Decisions",
        "### Evidence",
        "### Unresolved",
        "### Next actions",
        "### DONE",
        "### NEXT",
        "### REPOSITORY STATE",
    ):
        assert heading in stored.text, heading

    # 4. Session ingestion uses Geniffy session().save() inside the authorized project space.
    sess_res = await client_a.post(
        "/api/v1/memory/session/save",
        json={
            "scope": "repository",
            "workspace_id": ws_a,
            "repo_id": repo_a.id,
            "session_id": "sess-save-1",
            "title": "OpenCode handoff session",
            "messages": [
                {"role": "user", "content": "Summarize the shared memory contract."},
                {"role": "assistant", "content": "Geniffy is the shared source of truth; ORION maps project identity."},
            ],
        },
    )
    assert sess_res.status_code == 200, sess_res.text
    sbody = sess_res.json()
    assert sbody["status"] == "queued"
    assert sbody["messages_saved"] == 2
    saved_sessions = store.sessions[space_id]
    assert saved_sessions[-1]["session_id"] == "sess-save-1"
    assert saved_sessions[-1]["labels"]["agent_source"] == "orion"
    assert saved_sessions[-1]["labels"]["memory_type"] == "session.transcript"
    assert saved_sessions[-1]["labels"]["project_id"] == identity["project_id"]

    denied_session = await client_b.post(
        "/api/v1/memory/session/save",
        json={
            "scope": "repository",
            "workspace_id": ws_a,
            "repo_id": repo_a.id,
            "session_id": "sess-denied",
            "messages": [{"role": "user", "content": "Should be denied"}],
        },
    )
    assert denied_session.status_code == 403


@pytest.mark.asyncio
async def test_interoperability_uses_shared_space_provenance_and_fails_open(
    memory_env: dict[str, Any],
) -> None:
    client_a: AsyncClient = memory_env["client_a"]
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    repo_a2: Repository = memory_env["repo_a2"]
    ws_a: str = memory_env["ws_a"]
    store: FakeSpaceStore = memory_env["store"]
    svc: MemoryService = memory_env["svc"]

    space_a = svc.space_id_for(MemoryScope.REPOSITORY, repo_a.id)
    space_a2 = svc.space_id_for(MemoryScope.REPOSITORY, repo_a2.id)

    status_before = (
        await client_a.get(f"/api/v1/memory/status?repo_id={repo_a.id}&workspace_id={ws_a}")
    ).json()
    interop_before = {row["agent"]: row for row in status_before["interoperability"]}
    assert interop_before["opencode"]["status"] == "user_action_required"
    assert interop_before["antigravity"]["status"] == "user_action_required"
    assert interop_before["chatgpt"]["status"] == "blocked_by_external_configuration"

    # Direct MCP-style writes into each shared project space (no ORION MemorySyncEvent rows).
    await svc.client.add_memory(
        space_id=space_a,
        text="OpenCode exchange marker written directly into the shared space.",
        title="[Exchange Marker] OPENCODE-SPACE-1",
        labels={"agent_source": "opencode", "memory_type": "exchange.marker"},
    )
    await svc.client.add_memory(
        space_id=space_a,
        text="Codex exchange marker written directly into the shared space.",
        title="[Exchange Marker] CODEX-SPACE-1",
        labels={"agent_source": "codex", "memory_type": "exchange.marker"},
    )
    await svc.client.add_memory(
        space_id=space_a2,
        text="Antigravity source written into repo beta's shared space.",
        title="[Exchange Marker] ANTIGRAVITY-SPACE-1",
        labels={"agent_source": "antigravity", "memory_type": "exchange.marker"},
    )
    await svc.client.add_memory(
        space_id=space_a2,
        text="ChatGPT source written into repo beta's shared space.",
        title="[Exchange Marker] CHATGPT-SPACE-1",
        labels={"agent_source": "chatgpt", "memory_type": "exchange.marker"},
    )

    events = (await db.execute(select(MemorySyncEvent))).scalars().all()
    assert events == []

    status_a = (
        await client_a.get(f"/api/v1/memory/status?repo_id={repo_a.id}&workspace_id={ws_a}")
    ).json()
    interop_a = {row["agent"]: row for row in status_a["interoperability"]}
    assert interop_a["opencode"]["verified"] is True
    assert interop_a["opencode"]["status"] == "connected"
    assert "agent_source=opencode" in interop_a["opencode"]["detail"]
    assert interop_a["codex"]["verified"] is True
    assert interop_a["codex"]["status"] == "connected"
    assert interop_a["antigravity"]["verified"] is False
    assert interop_a["antigravity"]["status"] == "user_action_required"
    assert interop_a["kiro"]["verified"] is False
    assert interop_a["kiro"]["status"] == "user_action_required"
    assert interop_a["chatgpt"]["verified"] is False
    assert interop_a["chatgpt"]["status"] == "blocked_by_external_configuration"

    # Another repository's shared space cannot leak provenance into this repository.
    status_a2 = (
        await client_a.get(f"/api/v1/memory/status?repo_id={repo_a2.id}&workspace_id={ws_a}")
    ).json()
    interop_a2 = {row["agent"]: row for row in status_a2["interoperability"]}
    assert interop_a2["opencode"]["verified"] is False
    assert interop_a2["codex"]["verified"] is False
    assert interop_a2["antigravity"]["verified"] is True
    assert interop_a2["antigravity"]["status"] == "connected"
    assert interop_a2["chatgpt"]["verified"] is True
    assert interop_a2["chatgpt"]["status"] == "connected"

    # A failed shared-space lookup fails open without HTTP errors or fabricated connections.
    store.fail_source_reads = True
    try:
        degraded_res = await client_a.get(
            f"/api/v1/memory/status?repo_id={repo_a2.id}&workspace_id={ws_a}"
        )
    finally:
        store.fail_source_reads = False
    assert degraded_res.status_code == 200, degraded_res.text
    degraded = {row["agent"]: row for row in degraded_res.json()["interoperability"]}
    assert degraded["antigravity"]["verified"] is False
    assert degraded["antigravity"]["status"] == "user_action_required"
    assert degraded["chatgpt"]["verified"] is False
    assert degraded["chatgpt"]["status"] == "blocked_by_external_configuration"


@pytest.mark.asyncio
async def test_stale_processing_event_is_recovered_but_fresh_processing_is_not_stolen(
    memory_env: dict[str, Any],
) -> None:
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    ws_a: str = memory_env["ws_a"]
    svc: MemoryService = memory_env["svc"]
    store: FakeSpaceStore = memory_env["store"]

    stale = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref="run:stale-processing",
        title="Recovered stale processing event",
        summary="Fixed timeout and verified tests pass.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        evidence={"tests_passed": True},
        memory_service=svc,
    )
    assert stale is not None
    stale.status = "PROCESSING"
    stale.attempt_count = 1
    stale.last_attempted_at = datetime.utcnow() - timedelta(minutes=30)
    await db.commit()

    res = await process_pending_memory_sync_events(
        db, memory_service=svc, stale_processing_seconds=60
    )
    await db.commit()
    assert res["synced"] == 1
    await db.refresh(stale)
    assert stale.status == "SYNCED"

    fresh = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref="run:fresh-processing",
        title="Active concurrent worker lease",
        summary="Another worker is currently syncing this event.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        evidence={"tests_passed": True},
        memory_service=svc,
    )
    assert fresh is not None
    fresh.status = "PROCESSING"
    fresh.attempt_count = 1
    fresh.last_attempted_at = datetime.utcnow()
    await db.commit()

    calls_before = len(store.add_calls)
    res2 = await process_pending_memory_sync_events(
        db, memory_service=svc, stale_processing_seconds=60
    )
    await db.commit()
    assert res2["synced"] == 0
    await db.refresh(fresh)
    assert fresh.status == "PROCESSING"
    assert len(store.add_calls) == calls_before


@pytest.mark.asyncio
async def test_explicit_event_dispatch_skips_already_synced_event(
    memory_env: dict[str, Any],
) -> None:
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    ws_a: str = memory_env["ws_a"]
    svc: MemoryService = memory_env["svc"]
    store: FakeSpaceStore = memory_env["store"]

    ev = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref="run:explicit-skip",
        title="Verified dependency bump",
        summary="Upgraded package and verification tests pass.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        evidence={"tests_passed": True},
        memory_service=svc,
    )
    assert ev is not None
    await db.commit()

    first = await process_pending_memory_sync_events(db, memory_service=svc)
    await db.commit()
    assert first["synced"] == 1
    calls_after_sync = len(store.add_calls)

    again = await process_pending_memory_sync_events(db, event_id=ev.id, memory_service=svc)
    await db.commit()
    assert again["processed"] == 0
    assert again["skipped"] == 1
    assert len(store.add_calls) == calls_after_sync
    await db.refresh(ev)
    assert ev.status == "SYNCED"


@pytest.mark.asyncio
async def test_event_ids_filter_processes_only_requested_events(
    memory_env: dict[str, Any],
) -> None:
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    ws_a: str = memory_env["ws_a"]
    svc: MemoryService = memory_env["svc"]

    first_ev = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref="run:filtered-1",
        title="Filtered event one",
        summary="Verified fix one passes checks.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        evidence={"tests_passed": True},
        memory_service=svc,
    )
    second_ev = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref="run:filtered-2",
        title="Filtered event two",
        summary="Verified fix two passes checks.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        evidence={"tests_passed": True},
        memory_service=svc,
    )
    assert first_ev is not None and second_ev is not None
    await db.commit()

    summary = await process_pending_memory_sync_events(
        db, event_ids=[second_ev.id], memory_service=svc
    )
    await db.commit()
    assert summary["synced"] == 1
    await db.refresh(first_ev)
    await db.refresh(second_ev)
    assert second_ev.status == "SYNCED"
    assert first_ev.status == "PENDING"


@pytest.mark.asyncio
async def test_non_admin_member_cannot_retry_or_approve_shared_memory_events(
    memory_env: dict[str, Any],
) -> None:
    db: AsyncSession = memory_env["db"]
    repo_a: Repository = memory_env["repo_a"]
    user_a: str = memory_env["user_a"]
    user_b: str = memory_env["user_b"]
    ws_a: str = memory_env["ws_a"]
    svc: MemoryService = memory_env["svc"]
    client_a: AsyncClient = memory_env["client_a"]
    client_b: AsyncClient = memory_env["client_b"]

    ev = await enqueue_memory_sync_event(
        db,
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_a.id,
        requested_event_type=MemoryEventType.REPAIR_VERIFIED,
        source_ref="run:approval-gate",
        title="Manual approval pending event",
        summary="Verified fix awaiting human approval before remote sync.",
        user_id=user_a,
        workspace_id=ws_a,
        repo_id=repo_a.id,
        repository=repo_a.full_name,
        evidence={"tests_passed": True},
        memory_service=svc,
    )
    assert ev is not None
    ev.status = "AWAITING_APPROVAL"
    db.add(WorkspaceMember(workspace_id=ws_a, user_id=user_b, role="member"))
    await db.commit()

    denied = await client_b.post(
        "/api/v1/memory/sync/retry",
        json={"repo_id": repo_a.id, "event_ids": [ev.id], "dispatch_now": False},
    )
    assert denied.status_code == 200, denied.text
    assert denied.json()["requeued"] == 0
    await db.refresh(ev)
    assert ev.status == "AWAITING_APPROVAL"

    approved = await client_a.post(
        "/api/v1/memory/sync/retry",
        json={"repo_id": repo_a.id, "event_ids": [ev.id], "dispatch_now": False},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["requeued"] == 1
    await db.refresh(ev)
    assert ev.status == "PENDING"
