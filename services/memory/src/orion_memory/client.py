"""Geniffy Async SDK adapter with circuit breaker, timeouts, and error normalization."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable
from typing import Any

from geniffy import AsyncGeniffy

from orion_memory.exceptions import (
    MemoryCircuitOpenError,
    MemoryDisabledError,
    MemoryUnavailableError,
    OrionMemoryError,
    normalize_geniffy_error,
)
from orion_memory.identifiers import validate_space_id
from orion_memory.sanitization import sanitize_metadata, sanitize_text
from orion_memory.schemas import (
    MemoryDetailRecord,
    MemoryHealthStatus,
    MemoryRecord,
    MemoryScope,
    MemoryUsageSummary,
)

logger = logging.getLogger(__name__)


class _CircuitBreaker:
    """Lightweight time-based circuit breaker so Geniffy outages never stall ORION agents."""

    def __init__(self, *, failure_threshold: int = 3, recovery_seconds: float = 30.0) -> None:
        self._failure_threshold = max(1, failure_threshold)
        self._recovery_seconds = max(1.0, recovery_seconds)
        self._consecutive_failures = 0
        self._opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self._opened_at is None:
            return False
        return (time.monotonic() - self._opened_at) < self._recovery_seconds

    def record_success(self) -> None:
        self._consecutive_failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._failure_threshold:
            self._opened_at = time.monotonic()


class GeniffyMemoryClient:
    """Clean vendor abstraction over the official pinned Geniffy Python SDK."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        api_key: str = "",
        environment: str = "staging",
        base_url: str | None = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        client_factory: Callable[[], AsyncGeniffy] | None = None,
        failure_threshold: int = 3,
        circuit_recovery_seconds: float = 30.0,
    ) -> None:
        self.enabled = enabled
        self._api_key = (api_key or "").strip()
        self.environment = (environment or "staging").strip().lower()
        self._base_url = base_url.strip() if isinstance(base_url, str) and base_url.strip() else None
        self.timeout_seconds = max(1.0, float(timeout_seconds))
        self.max_retries = max(0, min(5, int(max_retries)))
        self._client_factory = client_factory
        self._sdk: AsyncGeniffy | None = None
        self._breaker = _CircuitBreaker(
            failure_threshold=failure_threshold,
            recovery_seconds=circuit_recovery_seconds,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.enabled and self._api_key)

    @property
    def is_circuit_open(self) -> bool:
        return self._breaker.is_open

    def _get_sdk(self) -> AsyncGeniffy:
        if not self.enabled:
            raise MemoryDisabledError("Geniffy memory integration is disabled.")
        if not self._api_key and self._client_factory is None:
            raise MemoryDisabledError("GENIFFY_API_KEY is not configured.")
        if self._sdk is None:
            if self._client_factory is not None:
                self._sdk = self._client_factory()
            else:
                self._sdk = AsyncGeniffy(
                    self._api_key,
                    base_url=self._base_url,
                    timeout=self.timeout_seconds,
                    max_retries=self.max_retries,
                    integration="orion-platform/0.2.0",
                )
        return self._sdk

    async def close(self) -> None:
        if self._sdk is not None:
            await self._sdk.close()
            self._sdk = None

    def _assert_ready(self) -> AsyncGeniffy:
        sdk = self._get_sdk()
        if self._breaker.is_open:
            raise MemoryCircuitOpenError("Geniffy circuit breaker is temporarily open due to prior failures.")
        return sdk

    def _handle_error(self, exc: Exception) -> OrionMemoryError:
        normalized = normalize_geniffy_error(exc)
        if isinstance(normalized, MemoryUnavailableError) and not isinstance(
            normalized, MemoryCircuitOpenError
        ):
            self._breaker.record_failure()
        return normalized

    async def check_health(self) -> MemoryHealthStatus:
        if not self.enabled:
            return MemoryHealthStatus(
                configured=bool(self._api_key),
                enabled=False,
                environment=self.environment,
                connected=False,
                circuit_open=False,
                status="disabled",
                detail="Geniffy memory is disabled via configuration.",
            )
        if not self._api_key and self._client_factory is None:
            return MemoryHealthStatus(
                configured=False,
                enabled=True,
                environment=self.environment,
                connected=False,
                circuit_open=False,
                status="misconfigured",
                detail="GENIFFY_API_KEY is missing.",
            )
        if self._breaker.is_open:
            return MemoryHealthStatus(
                configured=True,
                enabled=True,
                environment=self.environment,
                connected=False,
                circuit_open=True,
                status="degraded",
                detail="Geniffy circuit breaker is open; ORION continues running without semantic memory.",
            )
        try:
            sdk = self._get_sdk()
            await sdk.me()
            self._breaker.record_success()
            return MemoryHealthStatus(
                configured=True,
                enabled=True,
                environment=self.environment,
                connected=True,
                circuit_open=False,
                status="connected",
                detail="Geniffy API reachable.",
            )
        except Exception as exc:
            err = self._handle_error(exc)
            return MemoryHealthStatus(
                configured=True,
                enabled=True,
                environment=self.environment,
                connected=False,
                circuit_open=self._breaker.is_open,
                status="auth_error" if err.code == "memory_auth_error" else "unavailable",
                detail=str(err),
            )

    async def get_usage(self) -> MemoryUsageSummary:
        if not self.is_configured and self._client_factory is None:
            return MemoryUsageSummary(available=False, error="Geniffy not configured.")
        try:
            sdk = self._assert_ready()
            raw = await sdk.usage()
            self._breaker.record_success()
            return MemoryUsageSummary(available=True, raw=dict(raw or {}))
        except Exception as exc:
            err = self._handle_error(exc)
            return MemoryUsageSummary(available=False, error=str(err))

    async def detect_agent_provenance(
        self,
        *,
        space_id: str,
        agents: Iterable[str],
    ) -> set[str]:
        """Returns agents whose shared-space sources carry an ``agent_source`` label."""
        safe_space = validate_space_id(space_id)
        candidates = sorted({str(agent).strip().lower() for agent in agents if str(agent).strip()})
        if not candidates:
            return set()
        try:
            sdk = self._assert_ready()
            scoped = sdk.space(safe_space)
            observed: set[str] = set()
            for agent in candidates:
                page = await scoped.sources.list(limit=1, labels={"agent_source": agent})
                if int(getattr(page, "total", 0) or 0) > 0 or list(getattr(page, "sources", []) or []):
                    observed.add(agent)
            self._breaker.record_success()
            return observed
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def add_memory(
        self,
        *,
        space_id: str,
        text: str,
        title: str,
        external_id: str | None = None,
        labels: dict[str, str] | None = None,
        said_at: str | None = None,
        session: str | None = None,
        wait_for_indexing: bool = False,
        wait_timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            scoped = sdk.space(safe_space)
            # Geniffy rejects `session` on text-note writes (reserved strictly for
            # turn-based `messages=` ingestion without `external_id` / `said_at`).
            # Preserve session correlation inside `labels` instead.
            merged_labels = dict(labels) if labels else {}
            if session and "session_id" not in merged_labels:
                merged_labels["session_id"] = str(session)[:48]
            source = await scoped.memories.add(
                text=text,
                title=title,
                external_id=external_id,
                labels=merged_labels or None,
                said_at=said_at,
            )
            source_id = getattr(source, "id", None)
            source_status = str(getattr(source, "status", "reading"))
            if wait_for_indexing and source_id and not getattr(source, "done", False):
                waited = await scoped.sources.wait(
                    str(source_id),
                    timeout=max(2.0, min(60.0, float(wait_timeout_seconds))),
                    interval=1.5,
                )
                source_status = str(getattr(waited, "status", source_status))
            self._breaker.record_success()
            return {
                "source_id": source_id,
                "status": source_status,
                "external_id": getattr(source, "external_id", external_id),
            }
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def get_briefing(
        self,
        *,
        space_id: str,
        project: str | None = None,
        cue: str = "",
        budget_chars: int = 2200,
    ) -> str:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            brief = await sdk.space(safe_space).briefing(
                project=project,
                cue=cue,
                budget_chars=budget_chars,
            )
            self._breaker.record_success()
            return str(brief or "")
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def get_briefing_full(
        self,
        *,
        space_id: str,
        project: str | None = None,
        cue: str = "",
        budget_chars: int = 2600,
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            data = await sdk.space(safe_space).briefing_full(
                project=project,
                cue=cue,
                budget_chars=budget_chars,
            )
            self._breaker.record_success()
            return dict(data or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def retrieve_context(
        self,
        *,
        space_id: str,
        scope: MemoryScope,
        question: str,
        limit: int = 8,
        labels: dict[str, str] | None = None,
    ) -> tuple[str, list[MemoryRecord]]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            label_filter: dict[str, str | list[str]] | None = dict(labels) if labels else None
            full = await sdk.space(safe_space).context_full(
                question=question,
                limit=limit,
                with_sources=True,
                labels=label_filter,
            )
            self._breaker.record_success()
            context_text = str(full.get("context") or "")
            raw_memories = list(full.get("memories") or [])
            records = [
                _record_from_raw(raw_m, scope=scope, space_id=safe_space)
                for raw_m in raw_memories
                if isinstance(raw_m, dict)
            ]
            return context_text, records
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def search_memories(
        self,
        *,
        space_id: str,
        scope: MemoryScope,
        query: str,
        limit: int = 12,
        labels: dict[str, str] | None = None,
    ) -> list[MemoryRecord]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            label_filter: dict[str, str | list[str]] | None = dict(labels) if labels else None
            items = await sdk.space(safe_space).search(
                q=query,
                limit=limit,
                labels=label_filter,
            )
            self._breaker.record_success()
            return [_record_from_sdk(item, scope=scope, space_id=safe_space) for item in items]
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def ask_memory(
        self,
        *,
        space_id: str,
        question: str,
        labels: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            label_filter: dict[str, str | list[str]] | None = dict(labels) if labels else None
            ans = await sdk.space(safe_space).ask(question, labels=label_filter)
            self._breaker.record_success()
            mems = list(getattr(ans, "memories", None) or [])
            return {
                "answer": getattr(ans, "answer", None) or getattr(ans, "message", None) or str(ans),
                "clash": bool(getattr(ans, "clash", False)),
                "why": getattr(ans, "why", None),
                "sources": [
                    {
                        "id": getattr(getattr(m, "source", None), "id", None) or str(getattr(m, "id", "")),
                        "title": getattr(getattr(m, "source", None), "title", "") or getattr(m, "text", "")[:80],
                        "labels": dict(getattr(getattr(m, "source", None), "labels", {}) or {}),
                    }
                    for m in mems
                ],
            }
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def fetch_memory_detail(
        self,
        *,
        space_id: str,
        scope: MemoryScope,
        memory_id: int,
    ) -> MemoryDetailRecord:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            detail = await sdk.space(safe_space).memories.get(int(memory_id))
            self._breaker.record_success()
            mem_obj = getattr(detail, "memory", detail)
            hist_objs = list(getattr(detail, "history", []) or [])
            return MemoryDetailRecord(
                memory=_record_from_sdk(mem_obj, scope=scope, space_id=safe_space),
                quote=getattr(mem_obj, "quote", None),
                history=[_record_from_sdk(h, scope=scope, space_id=safe_space) for h in hist_objs],
            )
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def list_memories(
        self,
        *,
        space_id: str,
        scope: MemoryScope,
        limit: int = 30,
        cursor: int = 0,
        labels: dict[str, str] | None = None,
    ) -> tuple[list[MemoryRecord], int, int | None]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            label_filter: dict[str, str | list[str]] | None = dict(labels) if labels else None
            page = await sdk.space(safe_space).memories.list(
                limit=limit,
                cursor=cursor,
                labels=label_filter,
            )
            self._breaker.record_success()
            records = [_record_from_sdk(item, scope=scope, space_id=safe_space) for item in page.memories]
            return records, int(page.total), page.next
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def correct_memory(
        self,
        *,
        space_id: str,
        memory_id: int,
        text: str,
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            out = await sdk.space(safe_space).memories.correct(int(memory_id), text)
            self._breaker.record_success()
            return dict(out or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def delete_memory(
        self,
        *,
        space_id: str,
        memory_id: int,
    ) -> None:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            await sdk.space(safe_space).memories.delete(int(memory_id))
            self._breaker.record_success()
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def export_space(self, *, space_id: str) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            data = await sdk.space(safe_space).export()
            self._breaker.record_success()
            return dict(data or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def forget_space(self, *, space_id: str) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            out = await sdk.forget_space(safe_space)
            self._breaker.record_success()
            return dict(out or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def list_skills(
        self,
        *,
        space_id: str,
        project: str | None = None,
        limit: int = 50,
        include_retired: bool = False,
    ) -> list[dict[str, Any]]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            sp = sdk.space(safe_space)
            if include_retired:
                items = await sp.skills.retired(project=project, limit=limit)
            else:
                items = await sp.skills.list(project=project, limit=limit)
            self._breaker.record_success()
            return [dict(item) for item in (items or []) if isinstance(item, dict)]
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def match_skills(
        self,
        *,
        space_id: str,
        error: str,
        command: str | None = None,
        project: str | None = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        safe_space = validate_space_id(space_id)
        clean_err, _, block_reason = sanitize_text(str(error or "")[:3500])
        if block_reason or not clean_err.strip():
            return []
        clean_cmd = None
        if command:
            cmd_sanitized, _, cmd_blocked = sanitize_text(str(command)[:400])
            clean_cmd = None if cmd_blocked else cmd_sanitized
        try:
            sdk = self._assert_ready()
            items = await sdk.space(safe_space).skills.match(
                error=clean_err,
                command=clean_cmd,
                project=project,
                limit=max(1, min(10, int(limit))),
            )
            self._breaker.record_success()
            return [dict(item) for item in (items or []) if isinstance(item, dict)]
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def check_skill(
        self,
        *,
        space_id: str,
        skill_id: int,
        ok: bool,
        missing: list[str] | None = None,
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            out = await sdk.space(safe_space).skills.check(int(skill_id), ok=ok, missing=missing)
            self._breaker.record_success()
            return dict(out or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def skills_report(
        self,
        *,
        space_id: str,
        project: str | None = None,
        month: str | None = None,
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            out = await sdk.space(safe_space).skills.report(month=month, project=project)
            self._breaker.record_success()
            return dict(out or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def record_skill_outcome(
        self,
        *,
        space_id: str,
        skill_id: int,
        helped: bool,
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            out = await sdk.space(safe_space).skills.outcome(int(skill_id), helped=bool(helped))
            self._breaker.record_success()
            return dict(out or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def retire_skill(self, *, space_id: str, skill_id: int) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            out = await sdk.space(safe_space).skills.retire(int(skill_id))
            self._breaker.record_success()
            return dict(out or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def restore_skill(self, *, space_id: str, skill_id: int) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            out = await sdk.space(safe_space).skills.restore(int(skill_id))
            self._breaker.record_success()
            return dict(out or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def get_now(self, *, space_id: str, project: str | None = None) -> list[dict[str, Any]]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            items = await sdk.space(safe_space).now(project=project)
            self._breaker.record_success()
            return [dict(item) for item in (items or []) if isinstance(item, dict)]
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def get_episodes(
        self, *, space_id: str, project: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            items = await sdk.space(safe_space).episodes(project=project, limit=limit)
            self._breaker.record_success()
            return [dict(item) for item in (items or []) if isinstance(item, dict)]
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def get_lessons(
        self, *, space_id: str, project: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            items = await sdk.space(safe_space).lessons(project=project, limit=limit)
            self._breaker.record_success()
            return [dict(item) for item in (items or []) if isinstance(item, dict)]
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def get_intentions(
        self, *, space_id: str, status: str = "open", limit: int = 50
    ) -> list[dict[str, Any]]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            items = await sdk.space(safe_space).intentions(status=status, limit=limit)
            self._breaker.record_success()
            return [dict(item) for item in (items or []) if isinstance(item, dict)]
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def save_session_messages(
        self,
        *,
        space_id: str,
        session_id: str,
        messages: list[dict[str, Any]],
        title: str | None = None,
        labels: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Persists a sanitized conversation session into the authorized Geniffy space."""
        safe_space = validate_space_id(space_id)
        clean_messages: list[dict[str, Any]] = []
        for raw in messages:
            if not isinstance(raw, dict):
                continue
            role = str(raw.get("role") or "user")[:32]
            raw_content = str(raw.get("content") or "").strip()
            if not raw_content:
                continue
            clean_content, _, blocked = sanitize_text(raw_content[:3500], max_chars=3500)
            if blocked or not clean_content.strip():
                continue
            clean_messages.append({"role": role, "content": clean_content})
        if not clean_messages:
            return {"source_id": None, "status": "skipped", "messages_saved": 0}
        try:
            sdk = self._assert_ready()
            scoped = sdk.space(safe_space)
            safe_labels, _ = sanitize_metadata(labels or {})
            session_handle = scoped.session(
                str(session_id)[:120],
                title=(title or "ORION agent session")[:160],
                labels=safe_labels or None,
            )
            source = await session_handle.save(clean_messages)
            self._breaker.record_success()
            return {
                "source_id": getattr(source, "id", None) if source is not None else None,
                "status": str(getattr(source, "status", "queued")) if source is not None else "queued",
                "messages_saved": len(clean_messages),
            }
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def list_changes(
        self,
        *,
        space_id: str,
        since: int = 0,
        limit: int = 50,
    ) -> dict[str, Any]:
        """Returns incremental Geniffy memory changes for a scoped space."""
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            data = await sdk.space(safe_space).changes(since=max(0, int(since)), limit=max(1, min(200, int(limit))))
            self._breaker.record_success()
            return dict(data or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def put_file(
        self,
        *,
        space_id: str,
        path: str,
        text: str,
        labels: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Stores a sanitized project document in Geniffy Files inside a scoped space."""
        safe_space = validate_space_id(space_id)
        clean_text, _, blocked = sanitize_text(text, max_chars=8000)
        if blocked:
            raise ValueError(f"File content rejected by sanitizer: {blocked}")
        try:
            sdk = self._assert_ready()
            info = await sdk.space(safe_space).files.put(
                path=path.strip()[:240],
                text=clean_text,
                labels=dict(labels or {}) or None,
            )
            self._breaker.record_success()
            if hasattr(info, "model_dump"):
                return dict(info.model_dump())
            return {k: getattr(info, k, None) for k in ("path", "size", "updated_at", "labels")}
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def get_file(self, *, space_id: str, path: str) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            item = await sdk.space(safe_space).files.get(path)
            self._breaker.record_success()
            if hasattr(item, "model_dump"):
                return dict(item.model_dump())
            return {"path": path, "text": str(getattr(item, "text", "") or "")}
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def list_files(
        self,
        *,
        space_id: str,
        prefix: str = "/",
        limit: int = 100,
        cursor: int = 0,
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            page = await sdk.space(safe_space).files.list(prefix=prefix, limit=limit, cursor=cursor)
            self._breaker.record_success()
            if hasattr(page, "model_dump"):
                return dict(page.model_dump())
            return {"files": list(getattr(page, "files", []) or []), "next": getattr(page, "next", None)}
        except Exception as exc:
            raise self._handle_error(exc) from exc

    async def set_intention_status(
        self, *, space_id: str, intention_id: int, status: str = "done"
    ) -> dict[str, Any]:
        safe_space = validate_space_id(space_id)
        try:
            sdk = self._assert_ready()
            out = await sdk.space(safe_space).set_intention(int(intention_id), status=status)
            self._breaker.record_success()
            return dict(out or {})
        except Exception as exc:
            raise self._handle_error(exc) from exc


def _record_from_sdk(item: Any, *, scope: MemoryScope, space_id: str) -> MemoryRecord:
    source = getattr(item, "source", None)
    return MemoryRecord(
        id=int(getattr(item, "id", 0)),
        scope=scope,
        space_id=space_id,
        text=str(getattr(item, "text", "") or ""),
        kind=str(getattr(item, "kind", "detail") or "detail"),
        about=getattr(item, "about", None),
        status=str(getattr(item, "status", "current") or "current"),
        learned_at=getattr(item, "learned_at", None),
        said_at=getattr(item, "said_at", None),
        source_id=getattr(source, "id", None) if source else None,
        source_title=getattr(source, "title", None) if source else None,
        labels=dict(getattr(source, "labels", {}) or {}) if source else {},
    )


def _record_from_raw(raw: dict[str, Any], *, scope: MemoryScope, space_id: str) -> MemoryRecord:
    src = raw.get("source") if isinstance(raw.get("source"), dict) else {}
    return MemoryRecord(
        id=int(raw.get("id") or 0),
        scope=scope,
        space_id=space_id,
        text=str(raw.get("text") or ""),
        kind=str(raw.get("kind") or "detail"),
        about=raw.get("about"),
        status=str(raw.get("status") or "current"),
        learned_at=raw.get("learned_at"),
        said_at=raw.get("said_at"),
        source_id=src.get("id") if src else None,
        source_title=src.get("title") if src else None,
        labels=dict(src.get("labels") or {}) if src else {},
    )
