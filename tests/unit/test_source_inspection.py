import json

import pytest
from orion_api.services.repository_source import RepositorySourceError
from orion_orchestrator.source_inspection import file_page, search_source, source_candidates


def test_search_alternatives_and_subtree_are_real(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "auth.py").write_text(
        "API_KEY = get_key()\nSECRET = get_secret()\nPASSWORD = get_password()\n"
    )
    (tmp_path / "other.py").write_text("PASSWORD = irrelevant()\n")
    result = search_source(tmp_path, {"query": "API_KEY|SECRET|PASSWORD", "path": "src"})
    assert len(result["matches"]) == 3
    assert result["files_searched"] == ["src/auth.py"]
    assert result["truncated"] is False


def test_search_excludes_credentials_and_redacts_tokens(tmp_path):
    secret = "ghp_" + "a" * 40
    (tmp_path / ".env").write_text("PASSWORD=do-not-read")
    (tmp_path / "app.pem").write_text("PASSWORD=do-not-read")
    (tmp_path / "main.py").write_text(f"token = '{secret}'")
    result = search_source(tmp_path, {"query": "PASSWORD|token"})
    assert result["files_searched"] == ["main.py"]
    assert secret not in json.dumps(result)
    with pytest.raises(RepositorySourceError):
        search_source(tmp_path, {"query": "x", "path": "../"})
    with pytest.raises(RepositorySourceError):
        search_source(tmp_path, {"query": "(a+)+$"})


def test_source_pages_recover_tail_and_redact_before_slicing():
    secret = "ghp_" + "a" * 40
    original = "x" * 3990 + secret + "\nTAIL"
    first = file_page({"path": "main.py", "content": original})
    second = file_page({"path": "main.py", "content": original}, first["next_offset"])
    assert "TAIL" in second["content"]
    assert "a" * 10 not in first["content"] + second["content"]
    assert second["next_offset"] is None


def test_source_selection_prefers_implementation_over_manifests():
    result = source_candidates(
        ["README.md", "package.json", "src/auth.py", ".env", "private_key.pem"], "Find vulnerabilities", []
    )
    assert result[0] == "src/auth.py"
    assert ".env" not in result


def test_source_selection_prefers_app_code_over_alembic_migrations():
    result = source_candidates(
        [
            "backend/alembic/versions/7ebcad6e592b_initial_domain_models.py",
            "backend/app/routes.py",
        ],
        "Search for issues",
        [],
    )
    assert result[0] == "backend/app/routes.py"


def test_source_selection_prioritizes_handoff_paths_in_mention_order():
    from orion_orchestrator.source_inspection import paths_mentioned_in_text

    paths = [
        "services/api/src/orion_api/config.py",
        "services/api/src/orion_api/db/session.py",
        "src/auth.py",
        ".github/workflows/ci.yml",
    ]
    handoff = (
        "Handoff: fix services/api/src/orion_api/config.py then "
        "services/api/src/orion_api/db/session.py; ignore .github/workflows/ci.yml"
    )
    mentioned = paths_mentioned_in_text(handoff, paths)
    assert mentioned == [
        "services/api/src/orion_api/config.py",
        "services/api/src/orion_api/db/session.py",
        ".github/workflows/ci.yml",
    ]
    result = source_candidates(
        paths,
        "Implement the fix from the handoff and prepare a Draft PR",
        [],
        preferred_paths=mentioned[:2],
    )
    assert result[:2] == [
        "services/api/src/orion_api/config.py",
        "services/api/src/orion_api/db/session.py",
    ]


def test_scanner_selection_and_coverage(tmp_path):
    from orion_worker.security_scanner import SecurityScanningEngine

    (tmp_path / "app.py").write_text("eval(input())\n")
    coverage = {}
    engine = SecurityScanningEngine()
    findings = engine.scan_directory(tmp_path, "repo", active_scanners=["sast"], coverage=coverage)
    assert findings and coverage["files_scanned"] == ["app.py"]
    assert all(f.category == "sast" for f in findings)
    assert engine.scan_directory(tmp_path, "repo", active_scanners=["workflows"]) == []
