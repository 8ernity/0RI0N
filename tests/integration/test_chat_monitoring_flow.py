"""End-to-end integration tests for chat-driven continuous daily monitoring & Fix with ORION."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from orion_api.db.models import Installation, Repository, SecurityScan, VulnerabilityFinding
from orion_api.services.chat_monitoring import parse_monitoring_command, post_scan_findings_to_session
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def test_parse_monitoring_command_recognizes_enable_disable_and_ignores_questions() -> None:
    from orion_orchestrator.agent_runtime import _GREETING_ONLY_RE

    assert parse_monitoring_command("Start monitoring this repo for any type of vulnerabilities") == ("enable", "daily")
    assert parse_monitoring_command("Start monitoring this repo for any type of vulnerabilities.") == ("enable", "daily")
    assert parse_monitoring_command("Schedule hourly monitoring scans for this repository") == ("enable", "hourly")
    assert parse_monitoring_command("Stop monitoring this repo") == ("disable", "daily")
    assert parse_monitoring_command("How does monitoring work in ORION?") is None

    assert _GREETING_ONLY_RE.match("Hmm.")
    assert _GREETING_ONLY_RE.match("hmm")
    assert _GREETING_ONLY_RE.match("got it!")
    assert not _GREETING_ONLY_RE.match("Check vulnerabilities in this repo")


@pytest.mark.asyncio
async def test_chat_monitoring_daily_enrollment_scan_alert_fix_and_stop(
    auth_client: AsyncClient,
    test_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_session = test_session
    client = auth_client
    me_res = await client.get("/api/v1/auth/me")
    assert me_res.status_code == 200
    me_data = me_res.json()
    _user_id = me_data["id"]
    workspace_id = me_data["workspaces"][0]["workspace_id"]

    inst = Installation(
        id=f"inst_{uuid.uuid4().hex[:8]}",
        workspace_id=workspace_id,
        github_installation_id=918273,
        installation_owner="acme",
        active=True,
    )
    repo = Repository(
        id=f"repo_{uuid.uuid4().hex[:8]}",
        workspace_id=workspace_id,
        installation_id=inst.id,
        github_repo_id=445566,
        full_name="acme/api-service",
        default_branch="main",
        enabled=True,
        enable_monitoring=False,
        enable_draft_pr=True,
    )
    db_session.add_all([inst, repo])
    await db_session.commit()

    fake_source = SimpleNamespace(
        context=lambda: {"full_name": repo.full_name, "pinned_sha": "abc1234"},
        pin=lambda: _async_val("abc1234" * 5),
        tree=lambda: _async_val({"entries": []}),
    )

    async def fake_session_source(_session, _user, _db):
        return fake_source

    class FakeSourceCls:
        def __init__(self, _repo, _inst):
            pass

        async def pin(self):
            return "a" * 40

        async def tree(self):
            return {"entries": []}

        def context(self):
            return {"full_name": repo.full_name}

    monkeypatch.setattr("orion_api.routes.sessions.RepositorySource", FakeSourceCls)
    monkeypatch.setattr("orion_api.routes.sessions.session_source", fake_session_source)

    # 1. User selects repo in chat and asks ORION to monitor daily
    create_res = await client.post(
        "/api/v1/sessions",
        json={
            "repo_id": repo.id,
            "workspace_id": workspace_id,
            "title": "Monitor Security",
            "initial_prompt": "Start monitoring this repo for any type of vulnerabilities",
        },
    )
    assert create_res.status_code == 201
    session_id = create_res.json()["id"]

    await db_session.refresh(repo)
    assert repo.enable_monitoring is True
    assert (repo.monitoring_config_json or {}).get("scan_frequency") == "daily"
    assert (repo.monitoring_config_json or {}).get("alert_session_id") == session_id

    msgs_res = await client.get(f"/api/v1/sessions/{session_id}/messages")
    assert msgs_res.status_code == 200
    msgs = msgs_res.json()
    assert len(msgs) == 2
    assert "daily" in msgs[1]["content"].lower()
    assert msgs[1]["verification_json"]["monitoring_control"]["enabled"] is True

    # 2. Simulate a completed scheduled daily scan finding vulnerabilities
    scan = SecurityScan(
        id=f"scan_{uuid.uuid4().hex[:8]}",
        repo_id=repo.id,
        workspace_id=workspace_id,
        commit_sha="deadbeef" * 5,
        branch="main",
        scan_type="scheduled",
        status="completed",
        findings_count=2,
        critical_count=1,
        high_count=1,
        medium_count=0,
        low_count=0,
    )
    finding = VulnerabilityFinding(
        id=f"vuln_{uuid.uuid4().hex[:8]}",
        repo_id=repo.id,
        workspace_id=workspace_id,
        scan_id=scan.id,
        commit_sha=scan.commit_sha,
        branch="main",
        category="code",
        scanner="semgrep",
        fingerprint=f"fp_{uuid.uuid4().hex}",
        title="SQL Injection in user query builder",
        description="Unsanitized query interpolation",
        severity="critical",
        file_path="src/db/queries.py",
        line_start=42,
        sanitized_evidence="cursor.execute(f'SELECT * FROM users WHERE id={uid}')",
        remediation_guidance="Use parameterized SQL bindings.",
        status="open",
    )
    db_session.add_all([scan, finding])
    await db_session.commit()

    posted = await post_scan_findings_to_session(db_session, repo, scan)
    await db_session.commit()
    assert posted is not None
    # Idempotent retry should not duplicate the alert message
    posted_again = await post_scan_findings_to_session(db_session, repo, scan)
    assert posted_again is not None
    assert posted_again.id == posted.id

    # 3. Notification endpoint returns the chat-linked notification (no duplicate scan notification)
    notif_res = await client.get("/api/v1/notifications?unread_only=true")
    assert notif_res.status_code == 200
    items = notif_res.json()["items"]
    assert len(items) == 1
    assert "ORION sent a message" in items[0]["title"]
    assert items[0]["metadata_json"]["session_id"] == session_id
    assert items[0]["metadata_json"]["scan_id"] == scan.id

    # 4. A failing model call comes back as a readable JSON error, not an unhandled 500
    from orion_api.services.repository_source import RepositorySourceError

    fix_url = f"/api/v1/sessions/{session_id}/messages/{posted.id}/fix-vulnerabilities"

    class ProviderLimitRuntime:
        async def run_turn(self, **_kwargs):
            raise RepositorySourceError("MODEL_PROVIDER_FAILED", "Model inference failed: over the provider limit.", 502)

    class CrashingRuntime:
        async def run_turn(self, **_kwargs):
            raise RuntimeError("boom")

    for failing in (ProviderLimitRuntime(), CrashingRuntime()):
        async def failing_runtime(_ws_id, _db, runtime=failing):
            return runtime

        monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", failing_runtime)
        failed = await client.post(fix_url)
        assert failed.status_code == 502
        assert failed.json()["detail"] and "boom" not in str(failed.json()["detail"])

    await db_session.refresh(repo)  # the route rolls back; this test shares one session with the client
    # 5. Clicking "Fix with ORION" prepares remediation in the same chat session, with the chosen model
    seen_models: list[str] = []

    class FakeRuntime:
        async def run_turn(self, **kwargs):
            seen_models.append(kwargs["model"])
            return SimpleNamespace(
                content="Prepared parameterized query fix and Draft PR proposal.",
                reasoning="Verified parameter binding.",
                tool_calls=[],
                verification={
                    "draft_pr_proposal": {
                        "proposal_id": "prop-1",
                        "status": "pending_approval",
                        "repo_full_name": repo.full_name,
                        "base_branch": "main",
                        "head_branch": "orion/fix-sqli",
                        "title": "Fix SQL injection in query builder",
                        "files": [{"path": "src/db/queries.py", "status": "modified"}],
                    }
                },
            )

    async def fake_workspace_runtime(_ws_id, _db):
        return FakeRuntime()

    monkeypatch.setattr("orion_api.routes.sessions._workspace_runtime", fake_workspace_runtime)

    fix_res = await client.post(fix_url, json={"model": "gemini:picked-model"})
    assert fix_res.status_code == 200
    assert seen_models == ["gemini:picked-model"]
    fix_body = fix_res.json()
    assert fix_body["alert_message"]["verification_json"]["monitoring_alert"]["status"] == "fixed_proposed"
    assert fix_body["reply_message"]["verification_json"]["draft_pr_proposal"]["status"] == "pending_approval"

    # 6. User can stop monitoring from chat
    stop_res = await client.post(
        f"/api/v1/sessions/{session_id}/messages",
        json={"content": "Stop monitoring this repo"},
    )
    assert stop_res.status_code == 201
    await db_session.refresh(repo)
    assert repo.enable_monitoring is False

    # Baseline scan row should still exist in DB
    scans = (await db_session.scalars(select(SecurityScan).where(SecurityScan.repo_id == repo.id))).all()
    assert len(scans) >= 2


async def _async_val(val: Any) -> Any:
    return val
