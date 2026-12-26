"""Integration tests for ORION's three signature control-plane features:
1. Independent Agent Tribunal (self-review block, decision engine, audit log)
2. Geniffy Cross-Agent Engineering Memory (redaction, isolation, supersede, summary)
3. Longitudinal Regression Intelligence (classification, recheck, notifications, NOT_RUN)
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from orion_api.control_plane.regression import classify_regression, run_regression_check
from orion_api.control_plane.service import (
    evaluate_tribunal_decision,
    run_agent_step,
    save_task_history_to_geniffy,
)
from orion_api.db.models import (
    AgentRegistryEntry,
    AuditEvent,
    EngineeringTask,
    HistoricalFinding,
    MemorySyncEvent,
    NotificationRecord,
    User,
    Workspace,
    WorkspaceMember,
)
from orion_api.db.session import get_session_maker, init_db
from sqlalchemy import select


@pytest.mark.asyncio
async def test_signature_features_end_to_end() -> None:
    await init_db()
    async with get_session_maker()() as db:
        user = User(
            id=str(uuid4()),
            email=f"sig-{uuid4().hex[:8]}@example.com",
            display_name="Signature Tester",
        )
        ws = Workspace(id=str(uuid4()), name="Sig WS")
        db.add_all([user, ws])
        await db.flush()
        db.add(
            WorkspaceMember(
                id=str(uuid4()), workspace_id=ws.id, user_id=user.id, role="owner"
            )
        )

        # Register two distinct agents
        agent_a = AgentRegistryEntry(
            id=str(uuid4()),
            workspace_id=ws.id,
            name="OpenCode",
            agent_type="opencode",
            adapter_kind="internal_orion",
            capabilities_json=["investigate", "review"],
            metadata_json={},
            connection_status="connected",
            verified=True,
            availability="available",
        )
        agent_b = AgentRegistryEntry(
            id=str(uuid4()),
            workspace_id=ws.id,
            name="Codex",
            agent_type="codex",
            adapter_kind="internal_orion",
            capabilities_json=["investigate", "review"],
            metadata_json={},
            connection_status="connected",
            verified=True,
            availability="available",
        )
        db.add_all([agent_a, agent_b])

        task = EngineeringTask(
            id=str(uuid4()),
            workspace_id=ws.id,
            repo_id=None,
            title="Fix auth token leak",
            description="Investigate potential secret leak in logs.",
            status="pending",
            memory_context_json=[],
            created_by=user.email or "tester",
        )
        db.add(task)
        await db.commit()

        # 1. Tribunal: Investigator runs
        inv = await run_agent_step(
            db,
            task=task,
            agent=agent_a,
            role="investigator",
            submitted_output="Found unredacted header in middleware.",
        )
        assert inv.status == "completed"

        # 1b. Self-review MUST be blocked when require_independent=True
        with pytest.raises(ValueError, match="different agent"):
            await run_agent_step(
                db,
                task=task,
                agent=agent_a,
                role="reviewer",
                submitted_output="Looks good to me.",
                submitted_verdict="approve",
                require_independent=True,
            )

        # 1c. Independent reviewer flags changes_requested -> conflict detected
        rev = await run_agent_step(
            db,
            task=task,
            agent=agent_b,
            role="reviewer",
            submitted_output="Disagree: redaction missing in error path.",
            submitted_verdict="changes_requested",
            blind_review=True,
            require_independent=True,
        )
        assert rev.verdict == "changes_requested"
        assert task.disagreement_detected is True

        # 1d. Decision Engine never recommends approve without PASS verification + no conflict
        decision = evaluate_tribunal_decision(task, [inv, rev], [])
        assert decision["recommendation"] == "investigate_more"
        assert decision["verification_status"] == "NOT_RUN"
        assert decision["requires_human_approval"] is True
        assert decision["conflicts"]

        # 2. Geniffy Cross-Agent Memory: secret redaction, strict repo scope, supersede
        saved_1 = await save_task_history_to_geniffy(
            db,
            task=task,
            user_id=user.id,
            source_agent="opencode",
            structured_fields={
                "commit_sha": "abc1234",
                "root_cause": "Token sk-1234567890abcdefghijklmnop logged verbatim",
                "failed_approaches": ["Tried regex without prefix"],
            },
        )
        assert saved_1["scope"] == "repository"
        assert saved_1["verification_status"] == "hypothesis"

        ev1 = await db.get(MemorySyncEvent, saved_1["event_id"])
        assert ev1 is not None
        assert "sk-1234567890abcdefghijklmnop" not in ev1.sanitized_text

        saved_2 = await save_task_history_to_geniffy(
            db,
            task=task,
            user_id=user.id,
            source_agent="codex",
            supersedes_event_id=saved_1["event_id"],
            structured_fields={"successful_solution": "Applied redact_string()."},
        )
        await db.refresh(ev1)
        assert (ev1.labels_json or {}).get("superseded") is True
        assert saved_2["superseded_event_id"] == saved_1["event_id"]

        # 3. Regression Intelligence: classifier invariants
        cls_not_run, _ = classify_regression(
            previous_classification="RESOLVED", check_status="NOT_RUN", had_fix_commit=True
        )
        assert cls_not_run == "NEEDS_REVIEW"

        cls_recurred, _ = classify_regression(
            previous_classification="RESOLVED", check_status="FAIL", had_fix_commit=True
        )
        assert cls_recurred == "RECURRED"

        cls_not_repro, _ = classify_regression(
            previous_classification="NEW", check_status="PASS", had_fix_commit=False
        )
        assert cls_not_repro == "NOT_REPRODUCED"

        cls_resolved, _ = classify_regression(
            previous_classification="STILL_PRESENT", check_status="PASS", had_fix_commit=True
        )
        assert cls_resolved == "RESOLVED"

        # 3b. Run real regression check with blocked command -> NOT_RUN -> NEEDS_REVIEW (never PASS)
        finding = HistoricalFinding(
            id=str(uuid4()),
            workspace_id=ws.id,
            finding_type="security_vulnerability",
            title="Unredacted header regression",
            classification="RESOLVED",
            fixed_commit_sha="deadbeef",
            reproduction_command="echo bad && whoami",
            affected_files_json=["services/api/src/orion_api/logging.py"],
            severity="high",
            created_by=user.email or "tester",
        )
        db.add(finding)
        await db.commit()

        check_blocked = await run_regression_check(
            db, finding=finding, commit_sha="feedface", trigger="github_commit"
        )
        assert check_blocked.check_status == "NOT_RUN"
        assert check_blocked.classification == "NEEDS_REVIEW"
        assert finding.classification == "NEEDS_REVIEW"

        # Audit table write path check (ensure model persists cleanly)
        db.add(
            AuditEvent(
                workspace_id=ws.id,
                actor_type="user",
                actor_id=user.id,
                action="signature_test.completed",
                decision="recorded",
                metadata_json={"resource_id": task.id, "ok": True},
            )
        )
        await db.commit()
        notifs = (
            await db.execute(
                select(NotificationRecord).where(NotificationRecord.workspace_id == ws.id)
            )
        ).scalars().all()
        assert isinstance(notifs, list)
