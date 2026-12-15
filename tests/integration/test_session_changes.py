"""GET /api/v1/sessions/{id}/changes: per-file diff of the session workspace."""

import pytest
from httpx import AsyncClient
from orion_api.services.sandbox_service import get_sandbox_service


async def _new_session(client: AsyncClient) -> dict:
    response = await client.post(
        "/api/v1/sessions",
        json={"title": "Changes panel", "model": "claude-3-5-sonnet-latest", "mode": "autonomous"},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_changes_lists_edited_added_and_deleted_files_with_counts(auth_client: AsyncClient) -> None:
    session = await _new_session(auth_client)
    adapter = get_sandbox_service().adapter
    sandbox_id = session["sandbox_id"]

    clean = (await auth_client.get(f"/api/v1/sessions/{session['id']}/changes")).json()
    assert clean["available"] is True and clean["files"] == []

    await adapter.edit(sandbox_id, "README.md", "# Edited\nsecond line\n")
    await adapter.edit(sandbox_id, "docs/new.txt", "hello\nworld\n")
    body = (await auth_client.get(f"/api/v1/sessions/{session['id']}/changes")).json()

    by_path = {f["path"]: f for f in body["files"]}
    assert by_path["docs/new.txt"]["status"] == "added"
    assert (by_path["docs/new.txt"]["additions"], by_path["docs/new.txt"]["deletions"]) == (2, 0)
    assert by_path["docs/new.txt"]["patch"].startswith("@@")
    assert by_path["README.md"]["status"] == "modified"
    assert by_path["README.md"]["additions"] >= 2 and by_path["README.md"]["deletions"] >= 1
    assert body["additions"] == sum(f["additions"] for f in body["files"])
    assert body["deletions"] == sum(f["deletions"] for f in body["files"])


@pytest.mark.asyncio
async def test_changes_reports_unavailable_when_the_workspace_is_gone(auth_client: AsyncClient) -> None:
    session = await _new_session(auth_client)
    service = get_sandbox_service()
    await service.adapter.destroy(session["sandbox_id"])
    body = (await auth_client.get(f"/api/v1/sessions/{session['id']}/changes")).json()
    assert body["available"] is False and body["files"] == []
    assert "no longer open" in body["reason"]


@pytest.mark.asyncio
async def test_changes_for_an_unknown_session_is_404(auth_client: AsyncClient) -> None:
    assert (await auth_client.get("/api/v1/sessions/does-not-exist/changes")).status_code == 404


_PROPOSAL_DIFF = (
    "diff --git a/app/a.py b/app/a.py\n"
    "index 111..222 100644\n"
    "--- a/app/a.py\n"
    "+++ b/app/a.py\n"
    "@@ -1,2 +1,2 @@\n"
    "-old = 1\n"
    "+new = 2\n"
    " keep\n"
)


@pytest.mark.asyncio
async def test_changes_fall_back_to_the_saved_proposal_diff(auth_client: AsyncClient, test_session) -> None:
    from orion_api.db.models import Message

    session = await _new_session(auth_client)
    await get_sandbox_service().adapter.destroy(session["sandbox_id"])
    test_session.add(
        Message(
            session_id=session["id"],
            role="assistant",
            content="Prepared fixes.",
            verification_json={
                "draft_pr_proposal": {
                    "diff_preview": _PROPOSAL_DIFF,
                    "diff_truncated": True,
                    "head_branch": "orion/chat-fix-1",
                    "base_branch": "main",
                }
            },
        )
    )
    await test_session.commit()
    body = (await auth_client.get(f"/api/v1/sessions/{session['id']}/changes")).json()
    assert body["available"] is True and body["source"] == "proposal" and body["partial"] is True
    assert [f["path"] for f in body["files"]] == ["app/a.py"]
    assert (body["head_branch"], body["base_branch"]) == ("orion/chat-fix-1", "main")
    assert (body["additions"], body["deletions"]) == (1, 1)


@pytest.mark.asyncio
async def test_changes_prefer_the_full_saved_diff_over_the_preview(auth_client: AsyncClient, test_session) -> None:
    import json

    from orion_api.auth.crypto import encrypt_token
    from orion_api.db.models import Message

    session = await _new_session(auth_client)
    await get_sandbox_service().adapter.destroy(session["sandbox_id"])
    full = _PROPOSAL_DIFF + _PROPOSAL_DIFF.replace("app/a.py", "app/b.py")
    test_session.add(
        Message(
            session_id=session["id"],
            role="assistant",
            content="Prepared fixes.",
            verification_json={
                "draft_pr_proposal": {"diff_preview": _PROPOSAL_DIFF, "diff_truncated": True},
                "draft_pr_payload_encrypted": encrypt_token(json.dumps({"diff": full})),
            },
        )
    )
    await test_session.commit()
    body = (await auth_client.get(f"/api/v1/sessions/{session['id']}/changes")).json()
    assert body["partial"] is False
    assert [f["path"] for f in body["files"]] == ["app/a.py", "app/b.py"]
