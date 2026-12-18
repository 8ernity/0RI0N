"""Opt-in live Geniffy remote persistence and fresh-client retrieval test.

Excluded from default offline CI unless both ``RUN_LIVE_GENIFFY_SMOKE=1`` and
``GENIFFY_API_KEY`` are set. The test writes into disposable isolated repository
spaces and forgets them in ``finally`` so no production project space is touched.

This test uses ONE configured Geniffy credential for both the writer client and
the fresh reader client. It verifies real remote persistence, retrieval by a
brand-new client with no shared in-process state, and project-space isolation.
Agent names such as ``opencode`` and ``orion`` are logical provenance labels
recorded on the test records; they are NOT proof of independent OpenCode, ORION,
Codex, or ChatGPT authentication or participation.
"""

from __future__ import annotations

import os
import uuid

import pytest
from dotenv import load_dotenv
from orion_memory import (
    GeniffyMemoryClient,
    MemoryEventType,
    MemoryScope,
    MemoryService,
    StructuredHandoffPayload,
    VerificationStatus,
    build_repository_identity,
)

load_dotenv()

_LIVE_ENABLED = (
    os.getenv("RUN_LIVE_GENIFFY_SMOKE", "").strip().lower() in {"1", "true", "yes"}
    and bool((os.getenv("GENIFFY_API_KEY") or "").strip())
)


def _live_client() -> GeniffyMemoryClient:
    return GeniffyMemoryClient(
        enabled=True,
        api_key=os.environ["GENIFFY_API_KEY"],
        environment=os.getenv("GENIFFY_ENVIRONMENT", "staging"),
        base_url=os.getenv("GENIFFY_BASE_URL") or None,
        timeout_seconds=25.0,
        max_retries=2,
    )


@pytest.mark.skipif(
    not _LIVE_ENABLED,
    reason="Opt-in live test: set RUN_LIVE_GENIFFY_SMOKE=1 and GENIFFY_API_KEY to execute.",
)
@pytest.mark.asyncio
async def test_live_remote_persistence_fresh_client_retrieval_and_space_isolation() -> None:
    marker = f"OP-XAGENT_{uuid.uuid4().hex[:10]}"
    failed_marker = f"OP-FAILED_{uuid.uuid4().hex[:10]}"
    decoy_marker = f"OP-DECOY_{uuid.uuid4().hex[:10]}"
    repo_id = f"live-xagent-{uuid.uuid4().hex[:10]}"
    other_repo_id = f"live-xagent-other-{uuid.uuid4().hex[:10]}"
    identity = build_repository_identity(
        orion_repository_id=repo_id,
        repository_name="8ernity/ORION",
        repository_url="https://github.com/8ernity/ORION",
        environment=os.getenv("GENIFFY_ENVIRONMENT", "staging"),
    )
    other_identity = build_repository_identity(
        orion_repository_id=other_repo_id,
        repository_name="8ernity/ORION",
        repository_url="https://github.com/8ernity/ORION",
        environment=os.getenv("GENIFFY_ENVIRONMENT", "staging"),
    )

    writer_client = _live_client()
    writer = MemoryService(writer_client)
    space_id = writer.space_id_for(MemoryScope.REPOSITORY, repo_id)
    other_space_id = writer.space_id_for(MemoryScope.REPOSITORY, other_repo_id)
    assert space_id == identity.geniffy_space_id
    assert other_space_id == other_identity.geniffy_space_id
    assert space_id != other_space_id
    spaces_to_forget = [space_id, other_space_id]

    # Logical agent provenance labels; both are written through the single configured key.
    writer_agent = "opencode"
    second_agent = "orion"
    destination_agent = "orion"

    try:
        health = await writer_client.check_health()
        assert health.connected is True, f"Geniffy live health failed: {health.detail}"

        # 1. Exchange marker with explicit provenance labels persisted remotely.
        payload, sanitized, skip = writer.prepare_ingestion(
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            requested_event_type=MemoryEventType.EXCHANGE_MARKER,
            source_ref=f"exchange:{writer_agent}:{marker}",
            title=f"[Exchange Marker] {marker}",
            summary=(
                f"Exchange marker {marker}: live remote persistence check written by a client "
                f"labelled {writer_agent} using the single configured test credential."
            ),
            repository="8ernity/ORION",
            project_id=identity.project_id,
            repository_id=identity.repository_id,
            repository_name=identity.repository_name,
            repository_url=identity.repository_url,
            branch="main",
            agent_source=writer_agent,
            memory_type=MemoryEventType.EXCHANGE_MARKER.value,
            task_id="live-cross-task",
            visibility_scope="repository",
            extra_labels={"destination_agent": destination_agent, "exchange_marker": marker},
        )
        assert skip is None and payload is not None and sanitized is not None
        assert sanitized.blocked is False
        written = await writer.sync_prepared_memory(
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            event_type=MemoryEventType.EXCHANGE_MARKER.value,
            source_ref=f"exchange:{writer_agent}:{marker}",
            title=payload.title,
            sanitized_text=sanitized.text,
            labels=sanitized.metadata,
            wait_for_indexing=True,
            wait_timeout_seconds=45.0,
        )
        assert written.get("source_id")

        # 2. Failed-attempt memory persisted with a distinct logical author label.
        fail_payload, fail_sanitized, fail_skip = writer.prepare_ingestion(
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            requested_event_type=MemoryEventType.REPAIR_FAILED,
            source_ref=f"live:failed:{failed_marker}",
            title=f"Naive retry loop failed {failed_marker}",
            summary=(
                f"Failed approach {failed_marker}: unbounded retry loop exhausted the async "
                "connection pool during the live smoke task; use bounded backoff with pool_pre_ping."
            ),
            repository="8ernity/ORION",
            project_id=identity.project_id,
            repository_id=identity.repository_id,
            repository_name=identity.repository_name,
            repository_url=identity.repository_url,
            branch="main",
            agent_source=second_agent,
            memory_type=MemoryEventType.REPAIR_FAILED.value,
            task_id="live-cross-task",
            visibility_scope="repository",
            verification="pytest failed exit=1",
            evidence={"tests_status": "failed", "exit_code": 1},
        )
        assert fail_skip is None and fail_payload is not None and fail_sanitized is not None
        await writer.sync_prepared_memory(
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            event_type=MemoryEventType.REPAIR_FAILED.value,
            source_ref=f"live:failed:{failed_marker}",
            title=fail_payload.title,
            sanitized_text=fail_sanitized.text,
            labels=fail_sanitized.metadata,
            wait_for_indexing=True,
            wait_timeout_seconds=45.0,
        )

        # 3. Canonical seven-section handoff persisted to the same project space.
        handoff = StructuredHandoffPayload(
            repository="8ernity/ORION",
            branch="main",
            context=f"Fresh session test seeded by {marker}.",
            objective="Verify shared remote persistence and fresh-client retrieval.",
            completed="Wrote exchange marker, failed attempt, and handoff to the isolated Geniffy space.",
            decisions="Keep Geniffy as single shared memory; ORION maps canonical project identity.",
            evidence=f"Live marker {marker} accepted by Geniffy.",
            unresolved="Independent external agent authentication is not verified by this test.",
            next_actions=f"Fresh client retrieves marker {marker} and handoff sections.",
            source_agent=writer_agent,
            destination_agent=destination_agent,
            project_id=identity.project_id,
            repository_id=identity.repository_id,
            repository_url=identity.repository_url,
            task_id="live-cross-task",
            session_id="live-session-1",
            failed_approaches=f"Unbounded retry loop failed ({failed_marker}).",
            verified_knowledge="Bounded retry with pool_pre_ping passes tests.",
            verification_status=VerificationStatus.VERIFIED,
        )
        handoff_sanitized = writer.prepare_handoff(handoff=handoff)
        assert handoff_sanitized.blocked is False
        await writer.sync_prepared_memory(
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            event_type=MemoryEventType.SESSION_HANDOFF.value,
            source_ref="live:handoff:1",
            title="Session Handoff — 8ernity/ORION",
            sanitized_text=handoff_sanitized.text,
            labels=handoff_sanitized.metadata,
            wait_for_indexing=True,
            wait_timeout_seconds=45.0,
        )

        # 4. Write a decoy marker into a DIFFERENT repository space to test isolation.
        decoy_payload, decoy_sanitized, decoy_skip = writer.prepare_ingestion(
            scope=MemoryScope.REPOSITORY,
            owner_id=other_repo_id,
            requested_event_type=MemoryEventType.EXCHANGE_MARKER,
            source_ref=f"exchange:{writer_agent}:{decoy_marker}",
            title=f"[Exchange Marker] {decoy_marker}",
            summary=f"Isolation decoy marker {decoy_marker} must never appear in the primary project space.",
            repository="8ernity/ORION",
            project_id=other_identity.project_id,
            repository_id=other_identity.repository_id,
            repository_name=other_identity.repository_name,
            repository_url=other_identity.repository_url,
            branch="main",
            agent_source=writer_agent,
            memory_type=MemoryEventType.EXCHANGE_MARKER.value,
            task_id="live-cross-task",
            visibility_scope="repository",
            extra_labels={"destination_agent": destination_agent, "exchange_marker": decoy_marker},
        )
        assert decoy_skip is None and decoy_payload is not None and decoy_sanitized is not None
        await writer.sync_prepared_memory(
            scope=MemoryScope.REPOSITORY,
            owner_id=other_repo_id,
            event_type=MemoryEventType.EXCHANGE_MARKER.value,
            source_ref=f"exchange:{writer_agent}:{decoy_marker}",
            title=decoy_payload.title,
            sanitized_text=decoy_sanitized.text,
            labels=decoy_sanitized.metadata,
            wait_for_indexing=True,
            wait_timeout_seconds=45.0,
        )

        # 5. Fresh SDK client/service instance (empty in-process state) retrieves everything.
        reader_client = _live_client()
        reader = MemoryService(reader_client)
        try:
            ctx = await reader.retrieve_agent_context(
                task_query=f"{marker} {failed_marker} async connection pool handoff",
                repo_id=repo_id,
                repo_full_name="8ernity/ORION",
                include_user=False,
                include_workspace=False,
                include_repository=True,
                max_total_chars=12000,
            )
            prompt = ctx.prompt_block
            assert ctx.memory_count > 0, "Fresh session retrieved no memories from Geniffy"
            assert marker in prompt, "Fresh session did not retrieve exchange marker"
            assert failed_marker in prompt, "Fresh session did not retrieve failed attempt"
            assert decoy_marker not in prompt, "Memory from another repository space leaked in"

            # Direct remote listing proves the records persisted beyond the writer process.
            listed, total, _ = await reader_client.list_memories(
                space_id=space_id,
                scope=MemoryScope.REPOSITORY,
                limit=50,
            )
            assert total >= 3
            listed_text = "\n".join(item.text for item in listed)
            assert marker in listed_text
            assert failed_marker in listed_text
            assert decoy_marker not in listed_text

            # Scoped search confirms metadata persisted as labels on the memory source and
            # the fresh client can retrieve the canonical seven-section handoff.
            hits = await reader_client.search_memories(
                space_id=space_id,
                scope=MemoryScope.REPOSITORY,
                query=f"{marker} session handoff Context Objective Completed Decisions Evidence Unresolved Next actions",
                limit=10,
            )
            assert hits, "Scoped live search returned no memories"
            exchange_hit = next(
                (h for h in hits if "Exchange Marker" in (h.source_title or "")),
                None,
            )
            assert exchange_hit is not None, [
                {"title": h.source_title, "labels": h.labels} for h in hits
            ]
            hit_labels = exchange_hit.labels
            assert hit_labels.get("agent_source") == writer_agent
            assert hit_labels.get("project_id") == identity.project_id
            assert hit_labels.get("destination_agent") == destination_agent
            assert hit_labels.get("visibility_scope") == "repository"

            failed_hit = next(
                (h for h in hits if failed_marker in h.text),
                None,
            )
            assert failed_hit is not None, "Fresh client did not retrieve failed attempt"
            assert failed_hit.labels.get("agent_source") == second_agent
            assert failed_hit.labels.get("verification") == "failed"

            handoff_hit = next(
                (
                    h
                    for h in hits
                    if "### Context" in h.text
                    or "Session Handoff" in (h.source_title or "")
                ),
                None,
            )
            assert handoff_hit is not None, [
                {"title": h.source_title, "text": h.text[:120]} for h in hits
            ]
            handoff_text = handoff_hit.text
            handoff_labels = handoff_hit.labels
            for heading in (
                "### Context",
                "### Objective",
                "### Completed",
                "### Decisions",
                "### Evidence",
                "### Unresolved",
                "### Next actions",
            ):
                assert heading in handoff_text, heading
            assert handoff_labels.get("event_type") == MemoryEventType.SESSION_HANDOFF.value
            assert handoff_labels.get("agent_source") == writer_agent
            assert handoff_labels.get("destination_agent") == destination_agent
            assert handoff_labels.get("project_id") == identity.project_id
            assert any(
                src.get("event_type") == MemoryEventType.SESSION_HANDOFF.value
                for src in ctx.sources_summary
            ), ctx.sources_summary

            # Session transcript save surface is live and persists in the same isolated space.
            session_res = await reader.save_session_messages(
                scope=MemoryScope.REPOSITORY,
                owner_id=repo_id,
                session_id=f"live-session-{uuid.uuid4().hex[:8]}",
                title="Live fresh-client session",
                messages=[
                    {"role": "user", "content": f"Verify session save marker {marker}."},
                    {
                        "role": "assistant",
                        "content": "Session save persisted to the isolated live Geniffy space.",
                    },
                ],
                labels={
                    "agent_source": second_agent,
                    "memory_type": "session.transcript",
                    "project_id": identity.project_id,
                    "repository_id": identity.repository_id,
                    "repository_name": identity.repository_name,
                    "repository_url": identity.repository_url,
                },
            )
            assert session_res.get("messages_saved") == 2
            assert session_res.get("source_id")
        finally:
            await reader_client.close()
    finally:
        try:
            for target_space in spaces_to_forget:
                await writer_client.forget_space(space_id=target_space)
        finally:
            await writer_client.close()
