"""End-to-end integration test for ORION Multi-Agent Engineering Control Plane."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from orion_api.db.models import MemorySyncEvent
from orion_api.db.session import get_db_context, init_db
from orion_api.main import create_app
from sqlalchemy import select


@pytest.mark.asyncio
async def test_control_plane_end_to_end_workflow() -> None:
    await init_db()
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        # Authenticate via dev login as workspace admin
        login = await client.post(
            "/auth/login/dev",
            json={
                "github_user_id": 990101,
                "display_name": "Control Plane Tester",
                "workspace_name": "CP Test Workspace",
                "role": "admin",
            },
        )
        assert login.status_code == 200, login.text
        token = login.json()["session_token"]
        ws_id = login.json()["user"]["workspaces"][0]["workspace_id"]
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Discover & verify agents honestly (never fakes missing CLI)
        disc = await client.post(
            f"/api/v1/control-plane/agents/discover?workspace_id={ws_id}",
            headers=headers,
        )
        assert disc.status_code == 200, disc.text
        agents = disc.json()["agents"]
        assert len(agents) >= 4
        by_type = {a["agent_type"]: a for a in agents}
        assert by_type["orion"]["verified"] is True

        # Custom unavailable adapter must NEVER report as connected
        custom = await client.post(
            "/api/v1/control-plane/agents",
            headers=headers,
            json={
                "workspace_id": ws_id,
                "name": "Unavailable Custom Agent",
                "agent_type": "custom_missing",
                "adapter_kind": "unavailable",
                "capabilities": ["review"],
            },
        )
        assert custom.status_code == 201, custom.text
        verified_custom = await client.post(
            f"/api/v1/control-plane/agents/{custom.json()['id']}/verify",
            headers=headers,
        )
        assert verified_custom.status_code == 200
        assert verified_custom.json()["verified"] is False
        assert verified_custom.json()["connection_status"] == "unavailable"

        # 2. Create engineering task (pulls Geniffy Project Space context)
        created = await client.post(
            "/api/v1/control-plane/tasks",
            headers=headers,
            json={
                "workspace_id": ws_id,
                "title": "Verify multi-agent control plane workflow",
                "description": "Investigate repo status, run independent review, verify checks.",
            },
        )
        assert created.status_code == 201, created.text
        task_id = created.json()["id"]
        assert created.json()["status"] == "pending"

        # 3. Assign & run investigation with ORION internal adapter (real git status execution)
        inv = await client.post(
            f"/api/v1/control-plane/tasks/{task_id}/investigate",
            headers=headers,
            json={"agent_id": by_type["orion"]["id"]},
        )
        assert inv.status_code == 200, inv.text
        assert inv.json()["execution"]["status"] == "completed"
        assert inv.json()["execution"]["exit_code"] == 0
        assert "ORION internal investigator" in inv.json()["execution"]["raw_output"]

        # 4. Assign independent review by a second agent (flags disagreement cleanly)
        rev = await client.post(
            f"/api/v1/control-plane/tasks/{task_id}/review",
            headers=headers,
            json={
                "agent_id": by_type["codex"]["id"],
                "submitted_output": "Verdict: changes_requested — missing unit assertion.",
                "submitted_verdict": "changes_requested",
            },
        )
        assert rev.status_code == 200, rev.text
        assert rev.json()["task"]["disagreement_detected"] is True
        assert rev.json()["task"]["status"] == "awaiting_approval"
        assert "Human Review Flagged" in (rev.json()["task"]["consolidated_report"] or "")

        # 5. Independent verification: PASS, FAIL/NOT_RUN guards
        v_pass = await client.post(
            f"/api/v1/control-plane/tasks/{task_id}/verify",
            headers=headers,
            json={"command": "git status"},
        )
        assert v_pass.status_code == 200
        assert v_pass.json()["verification"]["status"] == "PASS"
        assert v_pass.json()["verification"]["exit_code"] == 0

        v_blocked = await client.post(
            f"/api/v1/control-plane/tasks/{task_id}/verify",
            headers=headers,
            json={"command": "git status && echo injected"},
        )
        assert v_blocked.status_code == 200
        assert v_blocked.json()["verification"]["status"] == "NOT_RUN"

        # 6. Request human approval for Draft PR
        ap = await client.post(
            f"/api/v1/control-plane/tasks/{task_id}/approvals",
            headers=headers,
            json={
                "action_type": "draft_pr",
                "proposed_changes": "Record independent review & verification evidence.",
            },
        )
        assert ap.status_code == 201, ap.text
        approval_id = ap.json()["id"]
        assert ap.json()["status"] == "pending"
        assert ap.json()["verification_status"] == "NOT_RUN"

        # 7. Developer approves decision
        dec = await client.post(
            f"/api/v1/control-plane/approvals/{approval_id}/decision",
            headers=headers,
            json={"decision": "approved", "decision_note": "Verified locally."},
        )
        assert dec.status_code == 200
        assert dec.json()["status"] == "approved"

        # 8. Retry preserves execution history & increments retry_count
        retried = await client.post(
            f"/api/v1/control-plane/tasks/{task_id}/retry",
            headers=headers,
        )
        assert retried.status_code == 200
        assert retried.json()["retry_count"] == 1
        assert retried.json()["status"] == "pending"

        # 9. Save engineering history to Geniffy Project Space (repository scope, never personal)
        synced = await client.post(
            f"/api/v1/control-plane/tasks/{task_id}/sync-memory",
            headers=headers,
        )
        assert synced.status_code == 200
        assert synced.json()["scope"] == "repository"
        event_id = synced.json()["event_id"]

        async with get_db_context() as db:
            row = await db.scalar(
                select(MemorySyncEvent).where(MemorySyncEvent.id == event_id)
            )
            assert row is not None
            assert row.scope == "repository"
            assert row.event_type == "control_plane.report"

        # Check timeline endpoint
        tl = await client.get(
            f"/api/v1/control-plane/timeline?workspace_id={ws_id}",
            headers=headers,
        )
        assert tl.status_code == 200
        assert len(tl.json()["events"]) >= 3
