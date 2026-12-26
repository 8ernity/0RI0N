"""High-level MemoryService facade consumed by ORION API routes, Orchestrator, and Worker."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from orion_memory.client import GeniffyMemoryClient
from orion_memory.exceptions import MemoryDisabledError, OrionMemoryError
from orion_memory.identifiers import build_external_id, build_repository_identity, build_space_id
from orion_memory.ingestion import (
    build_ingested_payload,
    render_handoff_document,
    render_memory_document,
)
from orion_memory.retrieval import (
    build_bounded_prompt_context,
    filter_and_deduplicate_items,
    strip_prompt_injection_lines,
)
from orion_memory.sanitization import sanitize_text
from orion_memory.schemas import (
    AgentSource,
    BuiltMemoryContext,
    IngestedMemoryPayload,
    MemoryDetailRecord,
    MemoryEventType,
    MemoryHealthStatus,
    MemoryRecord,
    MemoryScope,
    MemorySearchResult,
    MemoryUsageSummary,
    ProjectMemoryHighlights,
    RepositoryIdentity,
    RetrievedScopeContext,
    SanitizationResult,
    SkillRecord,
    SkillsSnapshot,
    StructuredHandoffPayload,
    TimelineStateSnapshot,
    VisibilityScope,
)

logger = logging.getLogger(__name__)


class MemoryService:
    """Orchestrates Geniffy memory retrieval, sanitization, ingestion, inspection, and deletion."""

    def __init__(self, client: GeniffyMemoryClient) -> None:
        self.client = client

    @property
    def is_available(self) -> bool:
        return self.client.is_configured

    def space_id_for(self, scope: MemoryScope | str, internal_owner_id: str) -> str:
        return build_space_id(
            scope,
            internal_owner_id,
            environment=self.client.environment,
        )

    def repository_identity(
        self,
        *,
        orion_repository_id: str,
        repository_name: str | None = None,
        repository_url: str | None = None,
        github_repository_id: str | int | None = None,
        geniffy_space_id: str | None = None,
    ) -> RepositoryIdentity:
        """Canonical project/GitHub identity mapped to the server-generated Geniffy space."""
        return build_repository_identity(
            orion_repository_id=orion_repository_id,
            repository_name=repository_name,
            repository_url=repository_url,
            github_repository_id=github_repository_id,
            environment=self.client.environment,
            geniffy_space_id=geniffy_space_id,
        )

    async def health(self) -> MemoryHealthStatus:
        return await self.client.check_health()

    async def usage(self) -> MemoryUsageSummary:
        return await self.client.get_usage()

    async def detect_agent_provenance(self, *, space_id: str, agents: Iterable[str]) -> set[str]:
        """Detects agents with real ``agent_source`` provenance in the shared space."""
        return await self.client.detect_agent_provenance(space_id=space_id, agents=agents)

    async def _safe_timeline_digest(
        self,
        *,
        space_id: str,
        project: str | None = None,
    ) -> str:
        """Fail-open digest of structured now/intentions/lessons from Geniffy Timeline & State."""
        lines: list[str] = []
        try:
            now_items = await self.client.get_now(space_id=space_id, project=project)
        except OrionMemoryError:
            now_items = []
        try:
            intentions = await self.client.get_intentions(space_id=space_id, status="open", limit=5)
        except OrionMemoryError:
            intentions = []
        try:
            lessons = await self.client.get_lessons(space_id=space_id, project=project, limit=5)
        except OrionMemoryError:
            lessons = []

        for item in now_items[:3]:
            text = _pick_item_text(item)
            if text:
                lines.append(f"- [now] {text[:200]}")
        for item in intentions[:4]:
            text = _pick_item_text(item)
            if text:
                lines.append(f"- [open_intention #{item.get('id', '?')}] {text[:200]}")
        for item in lessons[:4]:
            text = _pick_item_text(item)
            if text:
                lines.append(f"- [lesson] {text[:200]}")
        return strip_prompt_injection_lines("\n".join(lines))

    async def retrieve_agent_context(
        self,
        *,
        task_query: str,
        user_id: str | None = None,
        workspace_id: str | None = None,
        repo_id: str | None = None,
        repo_full_name: str | None = None,
        include_user: bool = True,
        include_workspace: bool = True,
        include_repository: bool = True,
        max_total_chars: int = 5500,
    ) -> BuiltMemoryContext:
        """Retrieves authorized historical context without ever raising on Geniffy outages."""
        if not self.client.enabled or (not self.client.is_configured and self.client._client_factory is None):
            return BuiltMemoryContext(enabled=False, degraded_reason="Geniffy integration disabled.")

        clean_query = (task_query or "").strip()[:500]
        scope_specs: list[tuple[MemoryScope, str]] = []
        if include_repository and repo_id:
            scope_specs.append((MemoryScope.REPOSITORY, repo_id))
        if include_workspace and workspace_id:
            scope_specs.append((MemoryScope.WORKSPACE, workspace_id))
        if include_user and user_id:
            scope_specs.append((MemoryScope.USER, user_id))

        if not scope_specs:
            return BuiltMemoryContext(enabled=True)

        retrieved: list[RetrievedScopeContext] = []
        for scope, owner_id in scope_specs:
            space_id = self.space_id_for(scope, owner_id)
            try:
                cue_text = clean_query or (f"Active engineering context for {repo_full_name}" if repo_full_name else "Active engineering session")
                briefing = await self.client.get_briefing(
                    space_id=space_id,
                    project=repo_full_name if scope == MemoryScope.REPOSITORY else None,
                    cue=cue_text,
                    budget_chars=2000 if scope == MemoryScope.REPOSITORY else 1200,
                )
                ctx_text = ""
                items: list[MemoryRecord] = []
                if clean_query:
                    ctx_text, items = await self.client.retrieve_context(
                        space_id=space_id,
                        scope=scope,
                        question=clean_query,
                        limit=8 if scope == MemoryScope.REPOSITORY else 5,
                    )
                timeline_summary = ""
                if scope == MemoryScope.REPOSITORY:
                    search_cue = clean_query or "failed approach handoff verified fix decision"
                    searched = await self.client.search_memories(
                        space_id=space_id,
                        scope=scope,
                        query=search_cue,
                        limit=8,
                    )
                    handoff_hits = await self.client.search_memories(
                        space_id=space_id,
                        scope=scope,
                        query="session handoff failed approach verified fix",
                        limit=4,
                    )
                    items = filter_and_deduplicate_items([*items, *searched, *handoff_hits], max_items=10)
                    timeline_summary = await self._safe_timeline_digest(
                        space_id=space_id, project=repo_full_name
                    )

                retrieved.append(
                    RetrievedScopeContext(
                        scope=scope,
                        space_id=space_id,
                        briefing=briefing,
                        context_text=ctx_text,
                        timeline_summary=timeline_summary,
                        items=items,
                    )
                )
            except OrionMemoryError as exc:
                logger.warning(
                    "Geniffy retrieval degraded for scope=%s (%s); continuing without scope memory.",
                    scope.value,
                    exc.code,
                )
                retrieved.append(
                    RetrievedScopeContext(
                        scope=scope,
                        space_id=space_id,
                        degraded=True,
                        error=str(exc),
                    )
                )

        return build_bounded_prompt_context(retrieved, max_total_chars=max_total_chars)

    def prepare_ingestion(
        self,
        *,
        scope: MemoryScope | str,
        owner_id: str,
        requested_event_type: MemoryEventType | str,
        source_ref: str,
        title: str,
        summary: str,
        repository: str | None = None,
        root_cause: str = "",
        resolution: str = "",
        verification: str = "",
        files_changed: list[str] | None = None,
        failed_command: str = "",
        recommended_next_action: str = "",
        commit_sha: str | None = None,
        session_id: str | None = None,
        evidence: dict[str, Any] | None = None,
        extra_labels: dict[str, Any] | None = None,
        project_id: str | None = None,
        repository_id: str | None = None,
        repository_name: str | None = None,
        repository_url: str | None = None,
        branch: str | None = None,
        agent_source: AgentSource | str | None = None,
        memory_type: str | None = None,
        task_id: str | None = None,
        related_memory_ids: list[str] | None = None,
        visibility_scope: VisibilityScope | str | None = None,
        created_at: str | None = None,
    ) -> tuple[IngestedMemoryPayload | None, SanitizationResult | None, str | None]:
        """Classifies and sanitizes an engineering event before queueing or syncing to Geniffy."""
        effective_repository_id = repository_id
        if effective_repository_id is None and MemoryScope(scope) == MemoryScope.REPOSITORY:
            effective_repository_id = owner_id
        payload, skip_reason = build_ingested_payload(
            scope=scope,
            requested_event_type=requested_event_type,
            source_ref=source_ref,
            title=title,
            summary=summary,
            repository=repository,
            root_cause=root_cause,
            resolution=resolution,
            verification=verification,
            files_changed=files_changed,
            failed_command=failed_command,
            recommended_next_action=recommended_next_action,
            commit_sha=commit_sha,
            session_id=session_id,
            evidence=evidence,
            extra_labels=extra_labels,
            project_id=project_id,
            repository_id=effective_repository_id,
            repository_name=repository_name,
            repository_url=repository_url,
            branch=branch,
            agent_source=agent_source,
            memory_type=memory_type,
            task_id=task_id,
            related_memory_ids=related_memory_ids,
            visibility_scope=visibility_scope,
            created_at=created_at,
        )
        if payload is None:
            return None, None, skip_reason

        sanitized = render_memory_document(payload)
        if sanitized.blocked:
            return None, sanitized, sanitized.block_reason
        return payload, sanitized, None

    def prepare_handoff(
        self,
        *,
        handoff: StructuredHandoffPayload,
    ) -> SanitizationResult:
        """Formats and sanitizes an explicit structured handoff prior to outbox queueing."""
        return render_handoff_document(handoff)

    async def sync_prepared_memory(
        self,
        *,
        scope: MemoryScope | str,
        owner_id: str,
        event_type: str,
        source_ref: str,
        title: str,
        sanitized_text: str,
        labels: dict[str, str] | None = None,
        said_at: str | None = None,
        session: str | None = None,
        wait_for_indexing: bool = False,
        wait_timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        """Pushes a pre-sanitized memory summary to the isolated Geniffy space."""
        if not self.client.enabled:
            raise MemoryDisabledError("Geniffy memory integration is disabled.")

        clean_text, _, block_reason = sanitize_text(sanitized_text)
        if block_reason:
            raise ValueError(f"Sanitization blocked outbound memory payload: {block_reason}")

        space_id = self.space_id_for(scope, owner_id)
        ext_id = build_external_id(scope, owner_id, event_type, source_ref)
        return await self.client.add_memory(
            space_id=space_id,
            text=clean_text,
            title=title[:160] or "ORION engineering memory",
            external_id=ext_id,
            labels=labels,
            said_at=said_at,
            session=session,
            wait_for_indexing=wait_for_indexing,
            wait_timeout_seconds=wait_timeout_seconds,
        )

    async def save_session_messages(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        session_id: str,
        messages: list[dict[str, Any]],
        title: str | None = None,
        labels: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Persists sanitized session turns into the authorized Geniffy space via session().save()."""
        if not self.client.enabled:
            raise MemoryDisabledError("Geniffy memory integration is disabled.")
        space_id = self.space_id_for(scope, owner_id)
        return await self.client.save_session_messages(
            space_id=space_id,
            session_id=session_id,
            messages=messages,
            title=title,
            labels=labels,
        )

    async def list_changes(self, *, scope: MemoryScope, owner_id: str, since: int = 0, limit: int = 50) -> dict[str, Any]:
        """Incremental changes (since cursor) for an authorized scope."""
        return await self.client.list_changes(
            space_id=self.space_id_for(scope, owner_id), since=since, limit=limit
        )

    async def put_file(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        path: str,
        text: str,
        labels: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Stores a sanitized project file inside the authorized Geniffy space."""
        return await self.client.put_file(
            space_id=self.space_id_for(scope, owner_id), path=path, text=text, labels=labels
        )

    async def inspect_scope(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        query: str = "",
        limit: int = 30,
        cursor: int = 0,
        repo_full_name: str | None = None,
    ) -> MemorySearchResult:
        space_id = self.space_id_for(scope, owner_id)
        if not self.client.is_configured and self.client._client_factory is None:
            return MemorySearchResult(scope=scope, space_id=space_id, query=query, memories=[], total=0)

        clean_query = (query or "").strip()
        highlights: ProjectMemoryHighlights | None = None

        if clean_query:
            items = await self.client.search_memories(
                space_id=space_id,
                scope=scope,
                query=clean_query,
                limit=limit,
            )
            filtered = filter_and_deduplicate_items(items, max_items=limit)
            briefing = await self.client.get_briefing(
                space_id=space_id,
                project=repo_full_name if scope == MemoryScope.REPOSITORY else None,
                cue=clean_query,
                budget_chars=2000,
            )
            if scope == MemoryScope.REPOSITORY:
                highlights = _extract_project_highlights(filtered, len(filtered))
            return MemorySearchResult(
                scope=scope,
                space_id=space_id,
                query=clean_query,
                memories=filtered,
                briefing=strip_prompt_injection_lines(briefing),
                total=len(filtered),
                highlights=highlights,
            )

        items, total, next_cursor = await self.client.list_memories(
            space_id=space_id,
            scope=scope,
            limit=limit,
            cursor=cursor,
        )
        sanitized_items = [
            item.model_copy(update={"text": strip_prompt_injection_lines(item.text)}) for item in items
        ]
        briefing = await self.client.get_briefing(
            space_id=space_id,
            project=repo_full_name if scope == MemoryScope.REPOSITORY else None,
            cue=f"Engineering briefing for {repo_full_name}" if repo_full_name else "",
            budget_chars=2000,
        )
        if scope == MemoryScope.REPOSITORY:
            highlights = _extract_project_highlights(sanitized_items, total)
        return MemorySearchResult(
            scope=scope,
            space_id=space_id,
            query="",
            memories=sanitized_items,
            briefing=strip_prompt_injection_lines(briefing),
            total=total,
            next_cursor=next_cursor,
            highlights=highlights,
        )

    async def fetch_memory(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        memory_id: int,
    ) -> MemoryDetailRecord:
        space_id = self.space_id_for(scope, owner_id)
        detail = await self.client.fetch_memory_detail(
            space_id=space_id,
            scope=scope,
            memory_id=memory_id,
        )
        safe_mem = detail.memory.model_copy(
            update={"text": strip_prompt_injection_lines(detail.memory.text)}
        )
        safe_hist = [
            h.model_copy(update={"text": strip_prompt_injection_lines(h.text)}) for h in detail.history
        ]
        return MemoryDetailRecord(
            memory=safe_mem,
            quote=strip_prompt_injection_lines(detail.quote) if detail.quote else None,
            history=safe_hist,
        )

    async def ask_scope(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        question: str,
        labels: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        space_id = self.space_id_for(scope, owner_id)
        result = await self.client.ask_memory(
            space_id=space_id,
            question=question.strip(),
            labels=labels,
        )
        return {
            "scope": scope.value,
            "space_id": space_id,
            "answer": strip_prompt_injection_lines(str(result.get("answer") or "")),
            "sources": result.get("sources") or [],
        }

    async def correct_scope_memory(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        memory_id: int,
        corrected_text: str,
    ) -> dict[str, Any]:
        clean_text, _, block_reason = sanitize_text(corrected_text)
        if block_reason:
            raise ValueError(f"Corrected memory text rejected by sanitizer: {block_reason}")
        space_id = self.space_id_for(scope, owner_id)
        return await self.client.correct_memory(
            space_id=space_id,
            memory_id=memory_id,
            text=clean_text,
        )

    async def delete_scope_memory(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        memory_id: int,
    ) -> None:
        space_id = self.space_id_for(scope, owner_id)
        await self.client.delete_memory(space_id=space_id, memory_id=memory_id)

    async def export_scope(self, *, scope: MemoryScope, owner_id: str) -> dict[str, Any]:
        space_id = self.space_id_for(scope, owner_id)
        return await self.client.export_space(space_id=space_id)

    async def forget_scope(self, *, scope: MemoryScope, owner_id: str) -> dict[str, Any]:
        space_id = self.space_id_for(scope, owner_id)
        return await self.client.forget_space(space_id=space_id)

    async def match_repair_skills(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        error: str,
        command: str | None = None,
        project: str | None = None,
        limit: int = 3,
    ) -> list[SkillRecord]:
        """Fail-open match of proven Geniffy skills for an observed CI or security error."""
        space_id = self.space_id_for(scope, owner_id)
        if not self.client.enabled or (not self.client.is_configured and self.client._client_factory is None):
            return []
        try:
            raw_items = await self.client.match_skills(
                space_id=space_id,
                error=error,
                command=command,
                project=project,
                limit=limit,
            )
            return [_normalize_skill(item) for item in raw_items]
        except OrionMemoryError as exc:
            logger.debug("Geniffy skill matching unavailable (%s): %s", exc.code, exc)
            return []

    async def report_skill_outcome(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        skill_id: int,
        helped: bool,
    ) -> dict[str, Any] | None:
        """Fail-open outcome attribution after real verification checks complete."""
        space_id = self.space_id_for(scope, owner_id)
        if not self.client.enabled or (not self.client.is_configured and self.client._client_factory is None):
            return None
        try:
            return await self.client.record_skill_outcome(
                space_id=space_id,
                skill_id=skill_id,
                helped=helped,
            )
        except OrionMemoryError as exc:
            logger.debug("Geniffy skill outcome failed (%s): %s", exc.code, exc)
            return None

    async def get_skills_overview(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        project: str | None = None,
        limit: int = 50,
    ) -> SkillsSnapshot:
        space_id = self.space_id_for(scope, owner_id)
        if not self.client.enabled or (not self.client.is_configured and self.client._client_factory is None):
            return SkillsSnapshot(scope=scope, space_id=space_id, project=project)
        active_raw = await self.client.list_skills(
            space_id=space_id, project=project, limit=limit, include_retired=False
        )
        try:
            retired_raw = await self.client.list_skills(
                space_id=space_id, project=project, limit=limit, include_retired=True
            )
        except OrionMemoryError:
            retired_raw = []
        try:
            report = await self.client.skills_report(space_id=space_id, project=project)
        except OrionMemoryError:
            report = {}
        return SkillsSnapshot(
            scope=scope,
            space_id=space_id,
            project=project,
            active=[_normalize_skill(item, retired=False) for item in active_raw],
            retired=[_normalize_skill(item, retired=True) for item in retired_raw],
            report=report,
        )

    async def retire_scope_skill(self, *, scope: MemoryScope, owner_id: str, skill_id: int) -> dict[str, Any]:
        return await self.client.retire_skill(
            space_id=self.space_id_for(scope, owner_id), skill_id=skill_id
        )

    async def restore_scope_skill(self, *, scope: MemoryScope, owner_id: str, skill_id: int) -> dict[str, Any]:
        return await self.client.restore_skill(
            space_id=self.space_id_for(scope, owner_id), skill_id=skill_id
        )

    async def get_timeline_state(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        project: str | None = None,
        limit: int = 25,
        intention_status: str = "open",
    ) -> TimelineStateSnapshot:
        space_id = self.space_id_for(scope, owner_id)
        if not self.client.enabled or (not self.client.is_configured and self.client._client_factory is None):
            return TimelineStateSnapshot(scope=scope, space_id=space_id, project=project)
        now_items = await self.client.get_now(space_id=space_id, project=project)
        episodes = await self.client.get_episodes(space_id=space_id, project=project, limit=limit)
        lessons = await self.client.get_lessons(space_id=space_id, project=project, limit=limit)
        intentions = await self.client.get_intentions(
            space_id=space_id, status=intention_status, limit=limit
        )
        return TimelineStateSnapshot(
            scope=scope,
            space_id=space_id,
            project=project,
            now=[_sanitize_dict_text(item) for item in now_items],
            episodes=[_sanitize_dict_text(item) for item in episodes],
            lessons=[_sanitize_dict_text(item) for item in lessons],
            intentions=[_sanitize_dict_text(item) for item in intentions],
        )

    async def update_intention_status(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        intention_id: int,
        status: str = "done",
    ) -> dict[str, Any]:
        return _sanitize_dict_text(
            await self.client.set_intention_status(
                space_id=self.space_id_for(scope, owner_id),
                intention_id=intention_id,
                status=status,
            )
        )

    async def resolve_matching_intentions(
        self,
        *,
        scope: MemoryScope,
        owner_id: str,
        keywords: list[str],
        max_close: int = 2,
    ) -> list[int]:
        """Fail-open closing of open Geniffy intentions that match a verified resolution."""
        if not self.client.enabled or (not self.client.is_configured and self.client._client_factory is None):
            return []
        terms = [t.strip().lower() for t in keywords if isinstance(t, str) and len(t.strip()) >= 4]
        if not terms:
            return []
        space_id = self.space_id_for(scope, owner_id)
        try:
            open_items = await self.client.get_intentions(space_id=space_id, status="open", limit=30)
            closed_ids: list[int] = []
            for item in open_items:
                if len(closed_ids) >= max_close:
                    break
                iid = item.get("id")
                if iid is None:
                    continue
                blob = " ".join(
                    str(item.get(k) or "") for k in ("title", "text", "description", "summary", "about")
                ).lower()
                if any(term in blob for term in terms):
                    await self.client.set_intention_status(
                        space_id=space_id,
                        intention_id=int(iid),
                        status="done",
                    )
                    closed_ids.append(int(iid))
            return closed_ids
        except OrionMemoryError as exc:
            logger.debug("Geniffy intention resolution skipped (%s): %s", exc.code, exc)
            return []


def _pick_item_text(item: dict[str, Any]) -> str:
    for key in ("title", "text", "summary", "lesson", "description", "what", "content", "name"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _sanitize_dict_text(item: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in item.items():
        out[k] = strip_prompt_injection_lines(v) if isinstance(v, str) else v
    return out


def _normalize_skill(raw: dict[str, Any], *, retired: bool | None = None) -> SkillRecord:
    raw_steps = raw.get("steps") or raw.get("playbook") or []
    if isinstance(raw_steps, str):
        steps = [strip_prompt_injection_lines(s.strip()) for s in raw_steps.splitlines() if s.strip()]
    elif isinstance(raw_steps, list):
        steps = [strip_prompt_injection_lines(str(s).strip()) for s in raw_steps if str(s).strip()]
    else:
        steps = []
    skill_id = int(raw.get("id") or raw.get("skill_id") or 0)
    is_retired = retired if retired is not None else bool(raw.get("retired") or raw.get("status") == "retired")
    raw_score = raw.get("score")
    score = float(raw_score) if isinstance(raw_score, (int, float)) else None
    return SkillRecord(
        id=skill_id,
        name=strip_prompt_injection_lines(str(raw.get("name") or raw.get("title") or f"Skill #{skill_id}")),
        title=strip_prompt_injection_lines(str(raw.get("title") or raw.get("name") or "")),
        description=strip_prompt_injection_lines(
            str(raw.get("description") or raw.get("applies_when") or raw.get("summary") or raw.get("when") or "")
        ),
        trigger=strip_prompt_injection_lines(
            str(raw.get("trigger") or raw.get("error_pattern") or raw.get("cue") or raw.get("applies_when") or "")
        ),
        fix_summary=strip_prompt_injection_lines(
            str(raw.get("fix") or raw.get("fix_summary") or raw.get("statement") or raw.get("resolution") or raw.get("why") or raw.get("text") or "")
        ),
        steps=steps[:8],
        project=str(raw.get("project")) if raw.get("project") else None,
        retired=is_retired,
        score=score,
        raw=_sanitize_dict_text(raw),
    )


def _extract_project_highlights(
    items: list[MemoryRecord],
    total: int,
) -> ProjectMemoryHighlights:
    latest_handoff: MemoryRecord | None = None
    latest_verified: MemoryRecord | None = None
    failed_attempts: list[MemoryRecord] = []

    ordered = sorted(items, key=lambda r: int(r.id), reverse=True)
    for item in ordered:
        ev = (item.labels.get("event_type") or "").lower()
        ver = (item.labels.get("verification") or "").lower()
        title_l = (item.source_title or "").lower()
        text_l = item.text.lower()

        if latest_handoff is None and (ev == "session.handoff" or "handoff" in title_l or "### done" in text_l):
            latest_handoff = item
        if latest_verified is None and (
            ver == "verified"
            and ev in ("repair.verified", "ci.failure.resolved", "security.finding.resolved", "pull_request.merged")
        ):
            latest_verified = item
        if ev == "repair.failed" or ver == "failed":
            failed_attempts.append(item)

    return ProjectMemoryHighlights(
        total_memories=total,
        latest_handoff=latest_handoff,
        latest_verified_fix=latest_verified,
        outstanding_failed_attempts=failed_attempts[:5],
        recent_memories=ordered[:5],
    )
