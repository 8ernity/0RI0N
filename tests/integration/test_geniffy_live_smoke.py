"""Opt-in live Geniffy API smoke test for Buildathon verification.

Excluded from default offline CI unless both `RUN_LIVE_GENIFFY_SMOKE=1`
and `GENIFFY_API_KEY` are explicitly configured in the environment.
Uses a disposable isolated test space and cleans it up in `finally`.
"""

from __future__ import annotations

import os
import uuid

import pytest
from dotenv import load_dotenv
from orion_memory import GeniffyMemoryClient, MemoryScope

load_dotenv()

_LIVE_ENABLED = (
    os.getenv("RUN_LIVE_GENIFFY_SMOKE", "").strip().lower() in {"1", "true", "yes"}
    and bool((os.getenv("GENIFFY_API_KEY") or "").strip())
)


@pytest.mark.skipif(
    not _LIVE_ENABLED,
    reason="Opt-in live smoke test: set RUN_LIVE_GENIFFY_SMOKE=1 and GENIFFY_API_KEY to execute.",
)
@pytest.mark.asyncio
async def test_live_geniffy_roundtrip_and_cleanup() -> None:
    env = os.getenv("GENIFFY_ENVIRONMENT", "staging")
    client = GeniffyMemoryClient(
        enabled=True,
        api_key=os.environ["GENIFFY_API_KEY"],
        environment=env,
        base_url=os.getenv("GENIFFY_BASE_URL") or None,
        timeout_seconds=20.0,
        max_retries=2,
    )
    disposable_space = f"orion_live_smoke_{uuid.uuid4().hex[:12]}"
    try:
        health = await client.check_health()
        assert health.connected is True, f"Geniffy live health failed: {health.detail}"

        marker = f"BUILDATHON_SMOKE_{uuid.uuid4().hex[:10]}"
        add_res = await client.add_memory(
            space_id=disposable_space,
            title="Live Geniffy Smoke Test Note",
            text=(
                f"Repository: 8ernity/ORION\n"
                f"Event: repair.verified\n"
                f"Summary: Synthetic smoke check marker {marker} verifying async memory add, wait, search, correct, delete.\n"
                f"Verification Status: verified"
            ),
            external_id=f"smoke:{marker}",
            labels={"scope": "repository", "event_type": "repair.verified", "smoke": "true"},
            wait_for_indexing=True,
            wait_timeout_seconds=45.0,
        )
        assert add_res["source_id"]

        brief = await client.get_briefing(space_id=disposable_space, cue=marker, budget_chars=1500)
        assert isinstance(brief, str)

        hits = await client.search_memories(
            space_id=disposable_space,
            scope=MemoryScope.REPOSITORY,
            query=marker,
            limit=5,
        )
        assert hits, "Expected indexed synthetic memory to be retrievable via Geniffy search()"
        target_id = hits[0].id

        detail = await client.fetch_memory_detail(
            space_id=disposable_space,
            scope=MemoryScope.REPOSITORY,
            memory_id=target_id,
        )
        assert detail.memory.id == target_id

        await client.correct_memory(
            space_id=disposable_space,
            memory_id=target_id,
            text=f"Corrected live smoke check marker {marker}: verified cleanly.",
        )

        await client.delete_memory(space_id=disposable_space, memory_id=target_id)
    finally:
        try:
            await client.forget_space(space_id=disposable_space)
        finally:
            await client.close()
