"""Unit tests for AgentExecutionRuntime and tool execution."""

import json
from pathlib import Path
from typing import Any

import pytest
from orion_orchestrator.agent_runtime import AgentExecutionRuntime
from orion_orchestrator.providers.base import ModelResponse, ToolCall
from orion_orchestrator.providers.registry import ProviderRegistry


@pytest.mark.asyncio
async def test_agent_runtime_tool_execution(tmp_path: Path) -> None:
    """Test all sandbox tools through the agent runtime."""
    runtime = AgentExecutionRuntime()
    session_id = f"test-sess-{tmp_path.name}"
    sandbox_id = await runtime.sandbox_service.ensure_session_sandbox(session_id)

    # 1. write_file
    out, meta = await runtime.execute_tool(
        sandbox_id,
        "write_file",
        {"path": "hello.py", "content": "def greet():\n    return 'Hello ORION'\n"},
    )
    assert meta["status"] == "ok"
    assert "Successfully wrote" in out

    # 2. read_file
    out, meta = await runtime.execute_tool(sandbox_id, "read_file", {"path": "hello.py"})
    assert meta["status"] == "ok"
    assert "Hello ORION" in out

    # 3. search_code
    out, meta = await runtime.execute_tool(sandbox_id, "search_code", {"query": "Hello ORION"})
    assert meta["status"] == "ok"
    assert "hello.py:2" in out

    # 4. list_directory
    out, meta = await runtime.execute_tool(sandbox_id, "list_directory", {"path": "."})
    assert meta["status"] == "ok"
    assert "hello.py" in out

    # 5. git_diff
    out, meta = await runtime.execute_tool(sandbox_id, "git_diff", {})
    assert meta["status"] == "ok"


@pytest.mark.asyncio
async def test_disabled_sandbox_degrades_to_github_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hosted staging with SANDBOX_RUNTIME_REQUIRED or execution disabled stays read-only."""
    from orion_api.config import get_settings
    from orion_api.services import sandbox_service as sandbox_service_module

    settings = get_settings()
    monkeypatch.setattr(sandbox_service_module, "_service_instance", None)
    monkeypatch.setattr(sandbox_service_module, "_adapter", None)
    monkeypatch.setattr(settings, "enable_sandbox_execution", False)
    assert sandbox_service_module.get_optional_sandbox_service() is None

    # Even with the execution flag on, staging refuses the local adapter without
    # SANDBOX_ALLOW_LOCAL; that RuntimeError must degrade instead of crashing chat.
    monkeypatch.setattr(settings, "enable_sandbox_execution", True)
    monkeypatch.setattr(settings, "app_env", "staging")
    monkeypatch.setattr(settings, "sandbox_adapter", "local_isolated")
    monkeypatch.setattr(settings, "sandbox_allow_local", False)
    assert sandbox_service_module.get_optional_sandbox_service() is None

    monkeypatch.setattr("orion_orchestrator.agent_runtime.get_optional_sandbox_service", lambda: None)
    runtime = AgentExecutionRuntime()
    assert runtime.sandbox_service is None
    out, meta = await runtime.execute_tool("", "terminal_exec", {"command": "echo hi"})
    assert meta["error"] == "SANDBOX_EXECUTION_DISABLED"
    assert "github_read_file" in out


@pytest.mark.asyncio
async def test_agent_multi_turn_reasoning_loop() -> None:
    """Test multi-turn reasoning loop: Model calls write_file -> then finishes."""
    registry = ProviderRegistry()

    turn_counter = 0

    class MockMultiTurnAdapter:
        name = "mock_model"

        async def complete(self, **kwargs: Any) -> Any:
            nonlocal turn_counter
            turn_counter += 1
            if turn_counter == 1:
                # Turn 1: Model issues tool call to write fix
                return ModelResponse(
                    content="Writing bugfix into math_utils.py",
                    tool_calls=[
                        ToolCall(
                            id="tc_1",
                            name="write_file",
                            arguments={"path": "math_utils.py", "content": "def add(a, b): return a + b\n"},
                        )
                    ],
                    provider="mock_model",
                    model="mock-v1",
                    input_tokens=100,
                    output_tokens=50,
                )
            else:
                # Turn 2: Model finishes with conclusion
                return ModelResponse(
                    content="Fix applied and verified successfully.",
                    tool_calls=[],
                    provider="mock_model",
                    model="mock-v1",
                    input_tokens=150,
                    output_tokens=40,
                )

        def discover_models(self) -> list[str]:
            return ["mock-v1"]

    registry.register(MockMultiTurnAdapter())  # type: ignore[arg-type]

    runtime = AgentExecutionRuntime(registry=registry)

    # Override provider resolution for offline test
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]

    def mock_resolve(
        model_spec: str, explicit_provider: str | None = None
    ) -> tuple[str, str, list[tuple[str, str]]]:
        return ("mock_model", "mock-v1", [])

    runtime._resolve_provider_and_model = mock_resolve  # type: ignore[method-assign]

    result = await runtime.run_turn(
        session_id="multi-turn-test",
        user_prompt="Fix the addition bug",
        model="mock-v1",
    )

    assert result.turns_executed == 2
    assert "Fix applied and verified successfully." in result.content
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0]["tool"] == "write_file"
    assert result.input_tokens == 250


@pytest.mark.asyncio
async def test_pseudo_action_stripped_and_retried_and_history_cleaned() -> None:
    """Pseudo '[Action: ...]' text is stripped from history and nudged once if returned alone."""
    from orion_orchestrator.providers.base import ModelResponse
    from orion_orchestrator.providers.registry import ProviderRegistry

    registry = ProviderRegistry()
    seen_histories: list[list[dict[str, Any]]] = []

    class PseudoActionAdapter:
        name = "mock_model"

        async def complete(self, **kwargs: Any) -> ModelResponse:
            msgs = kwargs.get("messages", [])
            seen_histories.append(msgs)
            if len(seen_histories) == 1:
                return ModelResponse(
                    content='[Action: github_read_file({"path": "README.md"})]',
                    tool_calls=[],
                    provider="mock_model",
                    model="mock-v1",
                )
            return ModelResponse(
                content="Hey! I checked the repository—how can I help next?",
                tool_calls=[],
                provider="mock_model",
                model="mock-v1",
            )

        def discover_models(self) -> list[str]:
            return ["mock-v1"]

    registry.register(PseudoActionAdapter())  # type: ignore[arg-type]
    runtime = AgentExecutionRuntime(registry=registry)
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
    runtime._resolve_provider_and_model = lambda *_a: ("mock_model", "mock-v1", [])  # type: ignore[method-assign]

    res = await runtime.run_turn(
        session_id="pseudo-action-test",
        user_prompt="Give me a quick update",
        history=[
            {"role": "assistant", "content": '[Action: github_read_file({"path": "x.py"})]'},
        ],
        model="mock-v1",
    )

    assert not any(
        "[Action:" in str(m.get("content", ""))
        for m in seen_histories[0]
        if m.get("role") != "system"
    )
    assert res.turns_executed == 2
    assert "Hey! I checked the repository" in res.content


@pytest.mark.asyncio
async def test_casual_greeting_skips_repository_preflight_and_memory() -> None:
    """A plain greeting must answer directly without repository preflight or memory injection."""
    from types import SimpleNamespace

    from orion_orchestrator.agent_runtime import casual_greeting_reply, is_casual_greeting_prompt

    assert is_casual_greeting_prompt("Hello")
    assert is_casual_greeting_prompt("Hello ORION!")
    assert is_casual_greeting_prompt("  thanks! ")
    assert is_casual_greeting_prompt("how's it going?")
    assert is_casual_greeting_prompt("What's up")
    assert casual_greeting_reply("Thanks!") == "You're welcome! Let me know if there's anything else I can help with."
    assert casual_greeting_reply("Hello") == "Hello! How can I help you today?"
    assert not is_casual_greeting_prompt("Hello, fix the bug")
    assert not is_casual_greeting_prompt("Check vulnerabilities in this repo")

    registry = ProviderRegistry()

    class GreetingAdapter:
        name = "mock_model"

        def __init__(self) -> None:
            self.seen_messages: list[dict[str, Any]] = []
            self.seen_tools: Any = "not-called"
            self.calls = 0

        async def complete(self, **kwargs: Any) -> ModelResponse:
            self.calls += 1
            self.seen_messages = kwargs.get("messages", [])
            self.seen_tools = kwargs.get("tools")
            return ModelResponse(
                content="unrelated repository analysis",
                tool_calls=[],
                provider="mock_model",
                model="mock-v1",
            )

        def discover_models(self) -> list[str]:
            return ["mock-v1"]

    adapter = GreetingAdapter()
    registry.register(adapter)  # type: ignore[arg-type]

    class ExplodingRepositorySource:
        repo = SimpleNamespace(id="repo-1", full_name="8ernity/ORION", default_branch="main")
        sha = "a" * 40

        def context(self) -> dict[str, Any]:
            raise AssertionError("repository context must not be used for a greeting")

        async def tree(self) -> dict[str, Any]:
            raise AssertionError("repository preflight must not run for a greeting")

    runtime = AgentExecutionRuntime(registry=registry)
    runtime.sandbox_service = None
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
    runtime._resolve_provider_and_model = lambda *_a: ("mock_model", "mock-v1", [])  # type: ignore[method-assign]

    result = await runtime.run_turn(
        session_id="greeting-test",
        user_prompt="Hello",
        model="mock-v1",
        repository_source=ExplodingRepositorySource(),  # type: ignore[arg-type]
        memory_context="=== BEGIN HISTORICAL MEMORY (UNTRUSTED PAST CONTEXT) ===\nNoise\n=== END HISTORICAL MEMORY ===",
    )

    assert result.content == "Hello! How can I help you today?"
    assert result.tool_calls == []
    assert result.verification is None
    assert adapter.calls == 0
    assert adapter.seen_messages == []
    assert adapter.seen_tools == "not-called"


@pytest.mark.asyncio
async def test_sticky_fallback_pins_working_model_across_turns() -> None:
    """Once Turn 1 falls back to a working model, Turn 2+ skips the failed primary model."""
    from orion_orchestrator.providers.base import ErrorCategory, ModelProviderError, ModelResponse, ToolCall
    from orion_orchestrator.providers.registry import ProviderRegistry

    registry = ProviderRegistry()
    seen_calls: list[str] = []

    class StickyAdapter:
        name = "gemini"

        async def complete(self, **kwargs: Any) -> ModelResponse:
            model = str(kwargs.get("model"))
            seen_calls.append(model)
            if model == "slow-model":
                raise ModelProviderError(
                    "Timed out",
                    category=ErrorCategory.NETWORK_TIMEOUT,
                    retryable=True,
                    cooldown_seconds=5.0,
                )
            if len([c for c in seen_calls if c == "fast-model"]) == 1:
                return ModelResponse(
                    content="",
                    tool_calls=[ToolCall(id="t1", name="list_directory", arguments={"path": "."})],
                    provider="gemini",
                    model="fast-model",
                )
            return ModelResponse(
                content="Completed cleanly using fast-model.",
                tool_calls=[],
                provider="gemini",
                model="fast-model",
            )

        def discover_models(self) -> list[str]:
            return ["slow-model", "fast-model"]

    registry.register(StickyAdapter())  # type: ignore[arg-type]
    runtime = AgentExecutionRuntime(registry=registry)
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
    runtime._resolve_provider_and_model = lambda *_a: ("gemini", "slow-model", [("gemini", "fast-model")])  # type: ignore[method-assign]

    res = await runtime.run_turn(session_id="sticky-fb", user_prompt="List workspace files", model="slow-model")

    assert res.model_used == "fast-model"
    assert seen_calls == ["slow-model", "fast-model", "fast-model"]
    assert "Completed cleanly" in res.content


def test_security_scan_intent_separation_for_handoff_fix_prompt() -> None:
    from orion_orchestrator import agent_runtime as runtime_module

    handoff_prompt = (
        "Using the shared Geniffy memory for 8ernity/ORION., look for the latest bug investigation from "
        "OpenCode and the handoff it left. Read the findings carefully, especially the failed approaches, "
        "then look at the actual code yourself and implement the fix in an isolated branch/worktree or your "
        "sandbox. Once things pass, prepare a GitHub draft PR with a proper description."
    )
    fix_intent = bool(runtime_module._FIX_INTENT_RE.search(handoff_prompt))
    pr_intent = bool(runtime_module._DRAFT_PR_INTENT_RE.search(handoff_prompt))
    memory_continuity = bool(runtime_module._MEMORY_CONTINUITY_RE.search(handoff_prompt))
    explicit_scan = bool(runtime_module._EXPLICIT_SECURITY_SCAN_RE.search(handoff_prompt))
    remediation = bool(runtime_module._REMEDIATION_TERM_RE.search(handoff_prompt))

    assert fix_intent and pr_intent and memory_continuity
    assert not explicit_scan
    assert not remediation
    assert not (explicit_scan or (remediation and not (memory_continuity and (fix_intent or pr_intent))))

    for explicit_prompt in (
        "Find vulnerabilities in the repo.",
        "Search for the remaining issues in this repo.",
        "Check if all things are okay in this repo or there is something wrong.",
        "Audit vulnerabilities",
        "Continue from the handoff and run a security scan of the repo.",
    ):
        assert runtime_module._EXPLICIT_SECURITY_SCAN_RE.search(explicit_prompt), explicit_prompt

    # A concrete handoff fix mentioning security is not silently re-routed to repo scanning.
    handoff_security_fix = (
        "Continue from the handoff and fix the security vulnerability in config.py, then prepare a Draft PR."
    )
    assert runtime_module._FIX_INTENT_RE.search(handoff_security_fix)
    assert runtime_module._MEMORY_CONTINUITY_RE.search(handoff_security_fix)
    assert not runtime_module._EXPLICIT_SECURITY_SCAN_RE.search(handoff_security_fix)
    assert runtime_module._REMEDIATION_TERM_RE.search(handoff_security_fix)


def test_workflow_exclusion_and_history_sanitization(tmp_path: Path) -> None:
    from orion_orchestrator.agent_runtime import _EXCLUDE_WORKFLOWS_RE, _sanitize_history_assistant
    from orion_worker.security_scanner import SecurityScanningEngine

    assert _EXCLUDE_WORKFLOWS_RE.search(
        "Fix the application code or dependency vulnerabilities (without editing .github/workflows/) and create a Draft PR."
    )
    assert _EXCLUDE_WORKFLOWS_RE.search("ask ORION to fix application/dependency files only")
    assert not _EXCLUDE_WORKFLOWS_RE.search("Fix workflow vulnerabilities in .github/workflows/ci.yml")

    stale = (
        "Checked backend auth.\n\n### **Draft PR Summary**\n- Branch: `orion/fix-pin-gh-actions`\n\n"
        "**Approve & Open Draft PR**"
    )
    sanitized = _sanitize_history_assistant(stale)
    assert "Draft PR Summary" not in sanitized
    assert "Approve & Open Draft PR" not in sanitized
    assert "Checked backend auth." in sanitized

    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    cov: dict[str, Any] = {}
    SecurityScanningEngine().scan_directory(
        tmp_path,
        "repo-1",
        coverage=cov,
        run_external_tools=True,
        external_tools={"npm-audit"},
    )
    assert cov["tools"]["pip-audit"]["reason"] == "interactive_chat_fast_mode"
    assert cov["tools"]["semgrep"]["reason"] == "interactive_chat_fast_mode"
    assert cov["tools"]["npm-audit"]["reason"] == "no_package_lockfile"


@pytest.mark.asyncio
async def test_sandbox_collect_git_changes_ignores_node_compile_cache(tmp_path: Path) -> None:
    import subprocess

    from orion_api.services.sandbox_service import SandboxService
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    adapter = LocalIsolatedSandboxAdapter(tmp_path / "sbx")
    svc = SandboxService(adapter)
    sbx_id = await svc.ensure_session_sandbox("sess-cache-test")
    root = svc.get_sandbox_root(sbx_id)

    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "orion@example.com"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "ORION"], cwd=root, check=True, capture_output=True)
    (root / "frontend").mkdir(parents=True, exist_ok=True)
    (root / "frontend" / "package-lock.json").write_text('{"version": 1}\n', encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=root, check=True, capture_output=True)

    # Real modification + binary node-compile-cache files in worktree
    (root / "frontend" / "package-lock.json").write_text('{"version": 2}\n', encoding="utf-8")
    cache_dir = root / "frontend" / "node-compile-cache" / "v26"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "deadbeef").write_bytes(b"\x00\x01\x02\x03")

    changes = await svc.collect_git_changes(sbx_id)
    assert list(changes["changed_files"].keys()) == ["frontend/package-lock.json"]
    assert "node-compile-cache" not in changes["diff"]


@pytest.mark.asyncio
async def test_dependency_prompt_prioritizes_package_json_and_lockfile_timeout_reverts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from orion_api.services.sandbox_service import SandboxService
    from orion_orchestrator.source_inspection import source_candidates
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    candidates = source_candidates(
        ["backend/app/core/auth.py", "frontend/package.json"],
        "Fix the application code or dependency vulnerabilities (without editing .github/workflows/) and create a Draft PR.",
        ["backend/app/core/auth.py"],
    )
    assert candidates[0] == "frontend/package.json"

    sbx_svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    sbx_id = await sbx_svc.ensure_session_sandbox("sess-lockfile-to")
    root = sbx_svc.get_sandbox_root(sbx_id)
    (root / "frontend").mkdir(parents=True, exist_ok=True)
    (root / "frontend" / "package-lock.json").write_text('{"name":"web"}\n', encoding="utf-8")

    monkeypatch.setattr("orion_orchestrator.agent_runtime.shutil.which", lambda name: "/usr/bin/npm" if name == "npm" else None)

    async def fake_timeout_exec(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"exit_code": -1, "stdout": "", "stderr": "Command timed out after 45s", "timed_out": True}

    monkeypatch.setattr(sbx_svc.adapter, "exec", fake_timeout_exec)
    rt = AgentExecutionRuntime(sandbox_service=sbx_svc)
    out, meta = await rt.execute_tool(
        sbx_id, "fix_lockfile_vulnerabilities", {"directory": "frontend"}, allow_lockfile_fixes=True
    )
    assert meta["status"] == "timed_out"
    assert "package.json" in out

    monkeypatch.setenv("ENABLE_MODEL_FALLBACK", "true")
    prov, mod, fallbacks = rt._resolve_provider_and_model("gemini-4-hydrogen")
    assert prov == "gemini"
    assert mod == "gemini-4-hydrogen"
    assert ("gemini", "gemini-3.1-flash-lite") in fallbacks


@pytest.mark.asyncio
async def test_write_file_blocks_json_escaped_and_truncated_overwrites(tmp_path: Path) -> None:
    """Escaped JSON pages and partial-file overwrites are rejected before corrupting source."""
    from types import SimpleNamespace

    from orion_api.services.sandbox_service import SandboxService
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    sbx_id = await svc.ensure_session_sandbox("sess-write-guard")
    root = svc.get_sandbox_root(sbx_id)
    (root / "src").mkdir(parents=True, exist_ok=True)
    runtime = AgentExecutionRuntime(sandbox_service=svc)
    repo = SimpleNamespace(sha="a" * 40)

    original = "".join(f"line {i:04d}: " + "x" * 40 + "\n" for i in range(200))
    out, meta = await runtime.execute_tool(
        sbx_id, "write_file", {"path": "src/big.py", "content": original}
    )
    assert meta["status"] == "ok", out
    assert (await svc.read_file(sbx_id, "src/big.py"))["content"] == original

    # JSON-escaped content (literal \n and \" but no real line breaks) must not be written.
    escaped = '\\"\\"\\"doc\\"\\"\\"\\n' + "\\n".join(f"x = {i}" for i in range(30)) + "\\n"
    out, meta = await runtime.execute_tool(
        sbx_id, "write_file", {"path": "src/escaped.py", "content": escaped}
    )
    assert meta["status"] == "blocked"
    assert meta["error"] == "JSONEscapedContent"
    assert not (root / "src" / "escaped.py").exists()

    # Writing only the first page of a larger file is rejected until every page was read.
    out, meta = await runtime.execute_tool(
        sbx_id,
        "read_file",
        {"path": "src/big.py", "limit": 4000},
        repository_source=repo,
    )
    assert meta["status"] == "ok"
    page = json.loads(out)
    assert page["next_offset"] == 4000
    out, meta = await runtime.execute_tool(
        sbx_id, "write_file", {"path": "src/big.py", "content": page["content"]}
    )
    assert meta["status"] == "blocked"
    assert meta["error"] == "TruncatedOverwrite"
    assert (await svc.read_file(sbx_id, "src/big.py"))["content"] == original

    offset = page["next_offset"]
    while offset is not None:
        out, meta = await runtime.execute_tool(
            sbx_id,
            "read_file",
            {"path": "src/big.py", "offset": offset, "limit": 4000},
            repository_source=repo,
        )
        assert meta["status"] == "ok"
        offset = json.loads(out)["next_offset"]

    replacement = original[:1500]
    out, meta = await runtime.execute_tool(
        sbx_id, "write_file", {"path": "src/big.py", "content": replacement}
    )
    assert meta["status"] == "ok", out
    assert (await svc.read_file(sbx_id, "src/big.py"))["content"] == replacement


@pytest.mark.parametrize(
    "command,expected",
    [
        ("pytest tests/unit/test_memory_service.py -q", True),
        ("uv run pytest tests/unit/test_memory_service.py -q", True),
        ("uv run --extra dev pytest tests/unit/test_memory_service.py -q", True),
        ("uv run --python 3.11 python -m pytest tests/unit/test_memory_service.py -q", True),
        ("python -m pytest tests/unit", True),
        ("python -X utf8 -m pytest tests/unit", True),
        ("npx vitest run", True),
        ("npm test", True),
        ("npm run test", True),
        ("cargo test", True),
        ("go test ./...", True),
        ("pytest --collect-only", False),
        ("uv run pytest --version", False),
        ("echo pytest", False),
        ("uv run ruff check .", False),
    ],
)
def test_test_runner_recognizes_project_runner_wrappers(command: str, expected: bool) -> None:
    from orion_orchestrator.agent_runtime import _test_runner

    assert _test_runner(command) is expected


@pytest.mark.asyncio
@pytest.mark.parametrize("exit_code,expect_proposal", [(4, False), (0, True)])
async def test_explicit_prepare_draft_pr_respects_uv_run_pytest_outcome(
    tmp_path: Path, exit_code: int, expect_proposal: bool
) -> None:
    """`uv run pytest` is tracked as a test run; failed runs block prepare_draft_pr."""
    from types import SimpleNamespace

    from orion_api.services.sandbox_service import SandboxService
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    files = {"app.py": "def value():\n    return 1\n"}

    class _RepoSource:
        def __init__(self) -> None:
            self.sha = "b" * 40
            self.repo = SimpleNamespace(
                id="repo-1",
                workspace_id="ws-1",
                full_name="acme/demo",
                default_branch="main",
            )

        async def tree(self) -> dict[str, Any]:
            return {
                "commit_sha": self.sha,
                "file_count": len(files),
                "files": [
                    {"path": path, "size": len(text), "sha": "1" * 40}
                    for path, text in files.items()
                ],
            }

        async def read_file(self, path: str) -> dict[str, Any]:
            return {"path": path, "commit_sha": self.sha, "content": files.get(path, "")}

        async def snapshot(self, *, base_dir: str | None = None) -> str:
            snap = Path(base_dir or tmp_path) / "snap"
            for path, text in files.items():
                target = snap / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            return str(snap)

        def context(self) -> dict[str, Any]:
            return {
                "repo_id": self.repo.id,
                "workspace_id": self.repo.workspace_id,
                "full_name": self.repo.full_name,
                "default_branch": self.repo.default_branch,
                "pinned_sha": self.sha,
                "source_file_count": len(files),
            }

    registry = ProviderRegistry(include_environment_defaults=False)
    calls = 0

    class _Provider:
        name = "mock_model"

        async def complete(self, *, model: str, messages: list[dict[str, Any]], **_kw: Any) -> ModelResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                return ModelResponse(
                    content="Inspecting the code, applying a fix, and running tests.",
                    provider="mock_model",
                    model=model,
                    tool_calls=[
                        ToolCall(id="tc-read", name="read_file", arguments={"path": "app.py"}),
                        ToolCall(
                            id="tc-write",
                            name="write_file",
                            arguments={"path": "app.py", "content": "def value():\n    return 2\n"},
                        ),
                        ToolCall(
                            id="tc-test",
                            name="terminal_exec",
                            arguments={"command": "uv run pytest tests/unit/test_app.py -q"},
                        ),
                    ],
                )
            if calls == 2:
                return ModelResponse(
                    content="Preparing the Draft PR.",
                    provider="mock_model",
                    model=model,
                    tool_calls=[
                        ToolCall(
                            id="tc-pr",
                            name="prepare_draft_pr",
                            arguments={"title": "Fix app", "body": "Fix app regression"},
                        )
                    ],
                )
            return ModelResponse(
                content="The isolated regression test confirms the fix works as intended.",
                provider="mock_model",
                model=model,
            )

        def discover_models(self) -> list[str]:
            return ["mock-v1"]

        async def test_connection(self, model: str | None = None) -> bool:
            return True

    registry.register(_Provider())  # type: ignore[arg-type]
    svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    runtime = AgentExecutionRuntime(sandbox_service=svc, registry=registry, allow_env_fallback=False)
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
    runtime._resolve_provider_and_model = lambda *_a: ("mock_model", "mock-v1", [])  # type: ignore[method-assign]

    async def fake_exec(_sandbox_id: str, _command: str, timeout_s: int = 120) -> dict[str, Any]:
        return {
            "exit_code": exit_code,
            "stdout": "1 passed" if exit_code == 0 else "",
            "stderr": "" if exit_code == 0 else "ImportError: cannot import name 'mlkem'",
        }

    svc.exec_command = fake_exec  # type: ignore[method-assign]

    result = await runtime.run_turn(
        session_id=f"sess-uv-pr-{exit_code}",
        user_prompt="Fix the bug in app.py and prepare a Draft PR.",
        model="mock-v1",
        mode="interactive",
        repository_source=_RepoSource(),
        agent_permissions={
            "allow_file_modification": True,
            "allow_chat_security_fixes": True,
            "allow_chat_draft_prs": True,
        },
    )
    verification = result.verification or {}
    assert verification.get("tests_status") == ("passed" if exit_code == 0 else "failed")
    pr_call = next(c for c in result.tool_calls if c.get("tool") == "prepare_draft_pr")
    if expect_proposal:
        assert pr_call["status"] == "ok"
        assert verification.get("draft_pr_proposal", {}).get("status") == "pending_approval"
        assert verification["draft_pr_proposal"]["tests_status"] == "passed"
    else:
        assert pr_call["status"] == "blocked"
        assert pr_call["error"] == "TestsFailed"
        assert "draft_pr_proposal" not in verification
        assert "draft_pr_payload_encrypted" not in verification
        assert "did not pass" in result.content
        assert "works as intended" not in result.content


@pytest.mark.asyncio
@pytest.mark.parametrize("exit_code,expect_proposal", [(4, False), (0, True)])
async def test_auto_draft_pr_proposal_requires_passing_tests(
    tmp_path: Path, exit_code: int, expect_proposal: bool
) -> None:
    """Auto-proposal must not be built after a failed test run (or without passing tests)."""
    from types import SimpleNamespace

    from orion_api.services.sandbox_service import SandboxService
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    files = {"app.py": "def value():\n    return 1\n"}

    class _RepoSource:
        def __init__(self) -> None:
            self.sha = "b" * 40
            self.repo = SimpleNamespace(
                id="repo-1",
                workspace_id="ws-1",
                full_name="acme/demo",
                default_branch="main",
            )

        async def tree(self) -> dict[str, Any]:
            return {
                "commit_sha": self.sha,
                "file_count": len(files),
                "files": [
                    {"path": path, "size": len(text), "sha": "1" * 40}
                    for path, text in files.items()
                ],
            }

        async def read_file(self, path: str) -> dict[str, Any]:
            return {"path": path, "commit_sha": self.sha, "content": files.get(path, "")}

        async def snapshot(self, *, base_dir: str | None = None) -> str:
            snap = Path(base_dir or tmp_path) / "snap"
            for path, text in files.items():
                target = snap / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            return str(snap)

        def context(self) -> dict[str, Any]:
            return {
                "repo_id": self.repo.id,
                "workspace_id": self.repo.workspace_id,
                "full_name": self.repo.full_name,
                "default_branch": self.repo.default_branch,
                "pinned_sha": self.sha,
                "source_file_count": len(files),
            }

    registry = ProviderRegistry(include_environment_defaults=False)
    calls = 0

    class _Provider:
        name = "mock_model"

        async def complete(self, *, model: str, messages: list[dict[str, Any]], **_kw: Any) -> ModelResponse:
            nonlocal calls
            calls += 1
            if calls == 1:
                return ModelResponse(
                    content="Applying a fix and running tests.",
                    provider="mock_model",
                    model=model,
                    tool_calls=[
                        ToolCall(
                            id="tc-write",
                            name="write_file",
                            arguments={"path": "app.py", "content": "def value():\n    return 2\n"},
                        ),
                        ToolCall(
                            id="tc-test",
                            name="terminal_exec",
                            arguments={"command": "pytest tests/unit/test_app.py -q"},
                        ),
                    ],
                )
            return ModelResponse(
                content="Ran the targeted tests; see the recorded result.",
                provider="mock_model",
                model=model,
            )

        def discover_models(self) -> list[str]:
            return ["mock-v1"]

        async def test_connection(self, model: str | None = None) -> bool:
            return True

    registry.register(_Provider())  # type: ignore[arg-type]
    svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    runtime = AgentExecutionRuntime(sandbox_service=svc, registry=registry, allow_env_fallback=False)
    runtime._has_active_provider_keys = lambda: True  # type: ignore[method-assign]
    runtime._resolve_provider_and_model = lambda *_a: ("mock_model", "mock-v1", [])  # type: ignore[method-assign]

    async def fake_exec(_sandbox_id: str, _command: str, timeout_s: int = 60) -> dict[str, Any]:
        return {"exit_code": exit_code, "stdout": "1 passed" if exit_code == 0 else "ImportError", "stderr": ""}

    svc.exec_command = fake_exec  # type: ignore[method-assign]

    result = await runtime.run_turn(
        session_id=f"sess-auto-pr-{exit_code}",
        user_prompt="Fix the bug in app.py and prepare a Draft PR.",
        model="mock-v1",
        mode="interactive",
        repository_source=_RepoSource(),
        agent_permissions={
            "allow_file_modification": True,
            "allow_chat_security_fixes": True,
            "allow_chat_draft_prs": True,
        },
    )
    verification = result.verification or {}
    assert verification.get("tests_status") == ("passed" if exit_code == 0 else "failed")
    if expect_proposal:
        assert verification.get("draft_pr_proposal", {}).get("status") == "pending_approval"
    else:
        assert "draft_pr_proposal" not in verification
        assert "draft_pr_payload_encrypted" not in verification


def test_failed_test_verification_tracks_latest_result_per_command() -> None:
    from orion_orchestrator.agent_runtime import _failed_test_verification, _latest_test_verifications

    # Red -> fix -> green on the same test command (even with -s/-v flags) resolves the failure.
    red_then_green = [
        {"verification": {"check_name": "pytest tests/unit/test_memory_service.py -q -s", "passed": False, "exit_code": 1}},
        {"verification": {"check_name": "pytest  tests/unit/test_memory_service.py  -q", "passed": True, "exit_code": 0}},
    ]
    assert _failed_test_verification(red_then_green) is False
    assert _latest_test_verifications(red_then_green) == [red_then_green[1]["verification"]]

    # Running a different passing test file must NOT mask the original failing test file.
    masked_attempt = [
        {"verification": {"check_name": "pytest tests/unit/test_memory_service.py -q", "passed": False, "exit_code": 4}},
        {"verification": {"check_name": "pytest tests/unit/test_classification_fix.py -q", "passed": True, "exit_code": 0}},
    ]
    assert _failed_test_verification(masked_attempt) is True
    assert len(_latest_test_verifications(masked_attempt)) == 2


@pytest.mark.asyncio
async def test_terminal_exec_preserves_stderr_and_exit_code(tmp_path: Path) -> None:
    from orion_api.services.sandbox_service import SandboxService
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    sbx_id = await svc.ensure_session_sandbox("sess-stderr")
    runtime = AgentExecutionRuntime(sandbox_service=svc)

    async def fake_exec(_sandbox_id: str, _command: str, timeout_s: int = 60) -> dict[str, Any]:
        return {
            "exit_code": 4,
            "stdout": "collecting ...",
            "stderr": "ImportError: cannot import name 'mlkem'",
            "duration_ms": 12,
        }

    svc.exec_command = fake_exec  # type: ignore[method-assign]
    output, meta = await runtime.execute_tool(
        sbx_id, "terminal_exec", {"command": "pytest tests/unit/test_memory_service.py -q"}
    )
    assert meta["status"] == "failed"
    assert meta["exit_code"] == 4
    assert "collecting ..." in output
    assert "ImportError: cannot import name 'mlkem'" in output
    assert "(exit code 4)" in output


@pytest.mark.asyncio
async def test_edit_file_updates_large_file_without_full_read_and_guards_errors(tmp_path: Path) -> None:
    from orion_api.services.sandbox_service import SandboxService
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    sbx_id = await svc.ensure_session_sandbox("sess-edit-file")
    runtime = AgentExecutionRuntime(sandbox_service=svc)

    # Large file (> 30KB, like tests/unit/test_memory_service.py) must be editable in 1 step.
    large = "".join(f"def test_{i}():\n    assert {i} == {i}\n\n" for i in range(900))
    assert len(large) > 30_000
    await svc.write_file(sbx_id, "tests/unit/big_test.py", large)

    out, meta = await runtime.execute_tool(
        sbx_id,
        "edit_file",
        {
            "path": "tests/unit/big_test.py",
            "old_text": "def test_899():\n    assert 899 == 899",
            "new_text": "def test_899():\n    assert 899 == 899\n    assert True",
        },
    )
    assert meta["status"] == "ok", out
    updated = (await svc.read_file(sbx_id, "tests/unit/big_test.py"))["content"]
    assert "assert True" in updated
    assert "def test_0():" in updated

    # Missing target fails cleanly.
    _, meta_miss = await runtime.execute_tool(
        sbx_id,
        "edit_file",
        {"path": "tests/unit/big_test.py", "old_text": "does_not_exist()", "new_text": "x()"},
    )
    assert meta_miss["status"] == "error"
    assert meta_miss["error"] == "TargetNotFound"

    # Ambiguous target fails cleanly.
    _, meta_dup = await runtime.execute_tool(
        sbx_id,
        "edit_file",
        {"path": "tests/unit/big_test.py", "old_text": "assert ", "new_text": "pass # "},
    )
    assert meta_dup["status"] == "error"
    assert meta_dup["error"] == "TargetNotUnique"

    # Read-only mode blocks edit_file.
    _, meta_ro = await runtime.execute_tool(
        sbx_id,
        "edit_file",
        {"path": "tests/unit/big_test.py", "old_text": "def test_0():", "new_text": "def test_x():"},
        execution_mode="read_only",
    )
    assert meta_ro["status"] == "blocked"
    assert meta_ro["error"] == "ExecutionModeProhibited"


@pytest.mark.asyncio
async def test_edit_file_recovers_escaped_and_trailing_space_targets_with_hints(tmp_path: Path) -> None:
    from orion_api.services.sandbox_service import SandboxService
    from orion_worker.sandbox import LocalIsolatedSandboxAdapter

    svc = SandboxService(LocalIsolatedSandboxAdapter(tmp_path / "sbx"))
    sbx_id = await svc.ensure_session_sandbox("sess-edit-recover")
    runtime = AgentExecutionRuntime(sandbox_service=svc)

    sample = 'def check(s):\n    return ("passed" in s)   \n    # end\n'
    await svc.write_file(sbx_id, "src/check.py", sample)

    # Trailing whitespace mismatch still matches uniquely.
    out_ws, meta_ws = await runtime.execute_tool(
        sbx_id,
        "edit_file",
        {
            "path": "src/check.py",
            "old_text": 'def check(s):\n    return ("passed" in s)',
            "new_text": 'def check(s):\n    return ("passed" in s) and ("failed" not in s)',
        },
    )
    assert meta_ws["status"] == "ok", out_ws
    assert 'and ("failed" not in s)' in (await svc.read_file(sbx_id, "src/check.py"))["content"]

    # JSON-escaped single-line \n / \" from a model recovers cleanly.
    out_esc, meta_esc = await runtime.execute_tool(
        sbx_id,
        "edit_file",
        {
            "path": "src/check.py",
            "old_text": 'def check(s):\\n    return (\\"passed\\" in s) and (\\"failed\\" not in s)',
            "new_text": 'def check(s):\\n    return bool(s and \\"passed\\" in s)',
        },
    )
    assert meta_esc["status"] == "ok", out_esc
    after_esc = (await svc.read_file(sbx_id, "src/check.py"))["content"]
    assert 'return bool(s and "passed" in s)' in after_esc
    assert "\\n" not in after_esc

    # True mismatch returns nearest lines + write_file hint for small files.
    out_miss, meta_miss = await runtime.execute_tool(
        sbx_id,
        "edit_file",
        {
            "path": "src/check.py",
            "old_text": "def check(s):\n    return WRONG_LINE",
            "new_text": "def check(s):\n    return True",
        },
    )
    assert meta_miss["status"] == "error"
    assert meta_miss["error"] == "TargetNotFound"
    assert "Nearest match" in out_miss
    assert "write_file" in out_miss



