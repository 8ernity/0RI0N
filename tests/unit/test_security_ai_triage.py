import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from orion_api.services.security_ai_triage import (
    FindingTriageBatch,
    FindingTriageDecision,
    should_suppress_finding,
    suppressed_decisions,
    verify_findings_with_ai,
    verify_findings_with_gateway,
)
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_worker.security_scanner import FindingRecord


def _finding(**overrides: Any) -> FindingRecord:
    values: dict[str, Any] = {
        "category": "sast",
        "scanner": "native-ast",
        "rule_id": "rule-1",
        "title": "Candidate issue",
        "description": "Deterministic scanner candidate",
        "severity": "medium",
        "confidence": "high",
        "file_path": "app.py",
        "line_start": 1,
        "sanitized_evidence": "candidate evidence",
    }
    values.update(overrides)
    return FindingRecord(**values)


def _decision(
    verdict: str = "false_positive",
    confidence: str = "high",
    explanation: str = "Concrete source evidence shows this is not actionable.",
    finding_id: str = "f0",
) -> FindingTriageDecision:
    return FindingTriageDecision(
        finding_id=finding_id,
        verdict=verdict,
        confidence=confidence,
        explanation=explanation,
    )


def test_ai_suppression_guardrails_keep_conservative_verdicts() -> None:
    assert should_suppress_finding(_finding(severity="medium"), _decision())
    assert should_suppress_finding(_finding(severity="high"), _decision())
    assert should_suppress_finding(_finding(severity="critical"), _decision())
    assert not should_suppress_finding(_finding(severity="high"), _decision(confidence="medium"))
    assert not should_suppress_finding(_finding(severity="critical"), _decision(confidence="medium"))
    assert not should_suppress_finding(_finding(severity="medium"), _decision(confidence="low"))
    assert not should_suppress_finding(_finding(severity="medium"), _decision(verdict="uncertain"))
    assert not should_suppress_finding(_finding(severity="medium"), _decision(verdict="true_positive"))
    assert not should_suppress_finding(
        _finding(severity="medium"), _decision(explanation="   ")
    )

    # High-impact credentials and official GitHub secret alerts are never hidden by AI.
    assert not should_suppress_finding(
        _finding(category="secret", scanner="orion-secret-patterns", severity="critical"),
        _decision(),
    )
    assert not should_suppress_finding(
        _finding(category="secret", scanner="orion-secret-patterns", severity="high"),
        _decision(),
    )
    assert should_suppress_finding(
        _finding(category="secret", scanner="orion-secret-patterns", severity="medium"),
        _decision(),
    )
    assert not should_suppress_finding(
        _finding(category="secret", scanner="github_secret_scanning", severity="low"),
        _decision(),
    )


class _RecordingGateway:
    primary_provider = "fake-provider"
    primary_model = "fake-model"

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def complete_structured(self, **kwargs: Any) -> tuple[FindingTriageBatch, dict[str, Any]]:
        self.calls.append(kwargs)
        candidates = kwargs["untrusted_context"][0]["candidates"]
        decisions = []
        for candidate in candidates:
            rule = candidate["rule_id"]
            if rule in {"fp-rule", "low-secret"}:
                decisions.append(
                    _decision(
                        finding_id=candidate["finding_id"],
                        explanation="Test fixture or placeholder value, not a real issue.",
                    )
                )
            else:
                decisions.append(
                    _decision(
                        finding_id=candidate["finding_id"],
                        verdict="true_positive",
                        explanation="Executable unsafe call on untrusted input.",
                    )
                )
        return FindingTriageBatch(decisions=decisions), {
            "provider": "fake-provider",
            "model": "fake-model",
            "estimated_cost_usd": 0.02,
        }


@pytest.mark.asyncio
async def test_ai_verification_filters_false_positives_and_never_sends_raw_secrets(
    tmp_path: Path,
) -> None:
    raw_secret = "ghp_" + "a" * 36
    (tmp_path / "app.py").write_text(
        f"import yaml\nplaceholder = '{raw_secret}'\n\ndef load(value):\n    return yaml.load(value)\n",
        encoding="utf-8",
    )
    (tmp_path / "secrets.py").write_text(f"GITHUB_TOKEN = '{raw_secret}'\n", encoding="utf-8")
    findings = [
        _finding(rule_id="fp-rule", severity="medium", file_path="app.py", line_start=5),
        _finding(
            category="secret",
            scanner="orion-secret-patterns",
            rule_id="low-secret",
            severity="low",
            file_path="secrets.py",
            line_start=1,
            sanitized_evidence="GITHUB_TOKEN = 'ghp_****************************'",
        ),
        _finding(rule_id="real-rule", severity="critical", file_path="app.py", line_start=5),
    ]
    gateway = _RecordingGateway()

    outcome = await verify_findings_with_gateway(
        gateway,
        findings,
        tmp_path,
        repository_name="acme/demo",
        run_id="scan-1",
    )

    assert outcome.status == "completed"
    assert outcome.verified == 3
    assert outcome.suppressed == 2
    suppressed = suppressed_decisions(findings, outcome)
    assert set(suppressed) == {id(findings[0]), id(findings[1])}
    summary = outcome.as_dict()
    assert summary["suppressed"] == 2
    assert summary["provider"] == "fake-provider"
    assert summary["model"] == "fake-model"
    assert summary["cost_usd"] == 0.02

    assert len(gateway.calls) == 1
    context = gateway.calls[0]["untrusted_context"][0]
    serialized = json.dumps(context)
    assert raw_secret not in serialized
    secret_candidate = next(c for c in context["candidates"] if c["category"] == "secret")
    assert secret_candidate["source_excerpt"] == ""
    sast_candidate = next(c for c in context["candidates"] if c["rule_id"] == "fp-rule")
    assert sast_candidate["source_excerpt"]
    assert "yaml.load" in sast_candidate["source_excerpt"]


@pytest.mark.asyncio
async def test_ai_verification_redacts_private_key_material_from_source_excerpts(
    tmp_path: Path,
) -> None:
    key_body = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQ" + "A" * 80
    (tmp_path / "tls.py").write_text(
        f"-----BEGIN PRIVATE KEY-----\n{key_body}\nvalue = 1\n", encoding="utf-8"
    )
    gateway = _RecordingGateway()
    outcome = await verify_findings_with_gateway(
        gateway,
        [_finding(rule_id="fp-rule", file_path="tls.py", line_start=3)],
        tmp_path,
        repository_name="acme/demo",
        run_id="scan-pem",
    )
    assert outcome.status == "completed"
    serialized = json.dumps(gateway.calls[0]["untrusted_context"][0])
    assert key_body not in serialized
    assert "-----BEGIN PRIVATE KEY-----" not in serialized


@pytest.mark.asyncio
async def test_ai_verification_fails_open_on_provider_error_and_partial_answers(
    tmp_path: Path,
) -> None:
    findings = [
        _finding(rule_id="one"),
        _finding(rule_id="two", severity="low"),
    ]

    class FailingGateway(_RecordingGateway):
        async def complete_structured(self, **kwargs: Any) -> tuple[FindingTriageBatch, dict[str, Any]]:
            raise RuntimeError("provider unavailable")

    failed = await verify_findings_with_gateway(
        FailingGateway(),
        findings,
        tmp_path,
        repository_name="acme/demo",
        run_id="scan-failed",
    )
    assert failed.status == "failed"
    assert failed.decisions == {}
    assert failed.remaining_unverified == 2
    assert "provider unavailable" in (failed.error or "")

    class PartialGateway(_RecordingGateway):
        async def complete_structured(self, **kwargs: Any) -> tuple[FindingTriageBatch, dict[str, Any]]:
            first = kwargs["untrusted_context"][0]["candidates"][0]
            return FindingTriageBatch(
                decisions=[
                    _decision(finding_id=first["finding_id"], verdict="true_positive")
                ]
            ), {"provider": "fake-provider", "model": "fake-model", "estimated_cost_usd": 0.01}

    partial = await verify_findings_with_gateway(
        PartialGateway(),
        findings,
        tmp_path,
        repository_name="acme/demo",
        run_id="scan-partial",
    )
    assert partial.status == "partial"
    assert partial.verified == 1
    assert partial.remaining_unverified == 1


@pytest.mark.asyncio
async def test_ai_verification_skips_when_workspace_has_no_provider(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def no_credentials(db: Any, workspace_id: str) -> list[Any]:
        return []

    monkeypatch.setattr(
        "orion_api.services.security_ai_triage.load_workspace_provider_credentials",
        no_credentials,
    )
    repo = SimpleNamespace(workspace_id="ws-1", max_cost_usd=1.0, model_name=None, full_name="acme/demo")
    outcome = await verify_findings_with_ai(
        object(),  # type: ignore[arg-type]
        repo,  # type: ignore[arg-type]
        [_finding()],
        tmp_path,
        run_id="scan-no-provider",
    )
    assert outcome.status == "skipped_no_provider"
    assert outcome.attempted == 0


def test_chat_monitoring_scanner_aliases_are_normalized() -> None:
    from orion_api.services.security_service import normalize_active_scanners

    assert normalize_active_scanners(["dependencies", "secrets", "code", "workflows"]) == [
        "sca",
        "secrets",
        "sast",
        "workflows",
    ]
    assert normalize_active_scanners([]) == ["sast", "sca", "secrets", "workflows"]


class _StaticSandbox:
    def __init__(self, root: Path) -> None:
        self.root = root

    def get_sandbox_root(self, sandbox_id: str) -> Path:
        return self.root


class _FakeRepositorySource:
    def __init__(self, root: Path) -> None:
        files = {}
        for name in ("app.py", "config.py"):
            data = (root / name).read_bytes()
            digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
            files[name] = {"path": name, "sha": digest}
        self._tree = {"files": list(files.values())}
        self.sha = "b" * 40
        self.repo = SimpleNamespace(id="repo-1", full_name="acme/chat-demo")

    async def tree(self) -> dict[str, Any]:
        return self._tree


@pytest.mark.asyncio
async def test_chat_sandbox_scan_uses_workspace_ai_filtering(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def run(user_input):\n    eval(user_input)\n", encoding="utf-8")
    (tmp_path / "config.py").write_text(
        "import yaml\n\ndef load(value):\n    return yaml.load(value)\n", encoding="utf-8"
    )
    gateway = _RecordingGateway()
    gateway.complete_structured = lambda **kwargs: _chat_scan_response(gateway, **kwargs)
    runtime = AgentExecutionRuntime(
        sandbox_service=_StaticSandbox(tmp_path),  # type: ignore[arg-type]
        allow_env_fallback=False,
        security_triage_gateway=gateway,
    )

    evidence = await runtime._run_sandbox_security_scan(
        "sandbox-1", _FakeRepositorySource(tmp_path)  # type: ignore[arg-type]
    )

    assert evidence["ai_triage"]["status"] == "completed"
    assert evidence["ai_triage"]["verified"] == 2
    assert evidence["ai_triage"]["suppressed"] == 1
    assert [f["path"] for f in evidence["findings"]] == ["app.py"]
    assert evidence["findings"][0]["rule_id"] == "py-code-execution-eval-exec"


async def _chat_scan_response(
    gateway: _RecordingGateway, **kwargs: Any
) -> tuple[FindingTriageBatch, dict[str, Any]]:
    gateway.calls.append(kwargs)
    candidates = kwargs["untrusted_context"][0]["candidates"]
    decisions = [
        _decision(
            finding_id=candidate["finding_id"],
            verdict="false_positive" if candidate["rule_id"] == "py-insecure-yaml-load" else "true_positive",
            explanation=(
                "Fixture demonstrates the pattern but is not an actionable finding."
                if candidate["rule_id"] == "py-insecure-yaml-load"
                else "Unsafe eval on input."
            ),
        )
        for candidate in candidates
    ]
    return FindingTriageBatch(decisions=decisions), {
        "provider": "fake-provider",
        "model": "fake-model",
        "estimated_cost_usd": 0.01,
    }


@pytest.mark.asyncio
async def test_chat_sandbox_scan_retains_findings_when_ai_fails(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def run(user_input):\n    eval(user_input)\n", encoding="utf-8")
    (tmp_path / "config.py").write_text("import yaml\nvalue = yaml.load(text)\n", encoding="utf-8")

    class FailingGateway:
        primary_provider = "fake-provider"
        primary_model = "fake-model"

        async def complete_structured(self, **kwargs: Any) -> Any:
            raise RuntimeError("upstream unavailable")

    runtime = AgentExecutionRuntime(
        sandbox_service=_StaticSandbox(tmp_path),  # type: ignore[arg-type]
        allow_env_fallback=False,
        security_triage_gateway=FailingGateway(),
    )
    evidence = await runtime._run_sandbox_security_scan(
        "sandbox-1", _FakeRepositorySource(tmp_path)  # type: ignore[arg-type]
    )

    assert evidence["ai_triage"]["status"] == "failed"
    assert {f["path"] for f in evidence["findings"]} == {"app.py", "config.py"}
