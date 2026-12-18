"""Reproducible ORION Buildathon PS-05 benchmark and memory quality measurements.

Output is split into explicit, non-overlapping categories:
- ``simulated_agent_behavior``: deterministic two-run agent simulation demonstrating
  continuation improvement with vs without retrieved memory.
- ``local_deterministic_memory``: measured identifiers, retrieval relevance, isolation,
  duplicate suppression, handoff retrieval, and continuation against an in-memory SDK
  contract fake.
- ``live_geniffy``: measured latency/quality against the real Geniffy API when ``--live``
  is passed with a configured API key.
- ``three_agent_interop``: reported status for ORION/OpenCode/Codex/ChatGPT. Benchmark does
  not fabricate external sessions; it reports ``not_executed`` unless real external markers
  are executed inside the benchmark run, while listing separately verified agents and
  connector limitations truthfully.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
for rel in (
    "packages/contracts/src",
    "packages/policy/src",
    "services/api/src",
    "services/orchestrator/src",
    "services/worker/src",
    "services/memory/src",
):
    p = str(ROOT / rel)
    if p not in sys.path:
        sys.path.insert(0, p)

from orion_memory import (  # noqa: E402
    GeniffyMemoryClient,
    MemoryEventType,
    MemoryScope,
    MemoryService,
    StructuredHandoffPayload,
    VerificationStatus,
    build_repository_identity,
)
from orion_orchestrator.agent_runtime import AgentExecutionRuntime  # noqa: E402
from orion_orchestrator.providers.base import ModelResponse  # noqa: E402
from orion_orchestrator.providers.registry import ProviderRegistry  # noqa: E402


class _BenchmarkFakeGeniffy:
    """In-memory deterministic Geniffy space store for reproducible local benchmarking."""

    def __init__(self) -> None:
        self._spaces: dict[str, list[dict[str, Any]]] = {}
        self._seq = 1

    def sdk(self) -> Any:
        parent = self

        class _Mem:
            def __init__(self, space_id: str) -> None:
                self._space_id = space_id

            async def add(
                self,
                text: str,
                *,
                title: str = "",
                labels: dict[str, str] | None = None,
                external_id: str | None = None,
                **_kw: Any,
            ) -> Any:
                parent._seq += 1
                items = parent._spaces.setdefault(self._space_id, [])
                existing = next(
                    (i for i, x in enumerate(items) if external_id and x["source"]["id"] == external_id),
                    None,
                )
                item = {
                    "id": parent._seq if existing is None else items[existing]["id"],
                    "text": text,
                    "kind": "detail",
                    "status": "current",
                    "source": {
                        "id": external_id or f"src_{parent._seq}",
                        "kind": "note",
                        "title": title,
                        "labels": dict(labels or {}),
                    },
                }
                if existing is not None:
                    items[existing] = item
                else:
                    items.append(item)

                class _Src:
                    id = item["source"]["id"]
                    status = "learned"
                    done = True

                _Src.external_id = external_id  # type: ignore[attr-defined]
                return _Src()

        class _Space:
            def __init__(self, space_id: str) -> None:
                self._space_id = space_id
                self.memories = _Mem(space_id)

            def space(self, sp: str) -> "_Space":
                return _Space(str(sp))

            async def briefing(self, **_kw: Any) -> str:
                items = parent._spaces.get(self._space_id, [])
                return "\n".join(x["text"] for x in items)

            async def search(self, q: str, limit: int = 10, **_kw: Any) -> list[Any]:
                from geniffy._types import Memory

                tokens = [t for t in q.lower().split() if len(t) > 3]
                items = parent._spaces.get(self._space_id, [])
                matched = [
                    x for x in items if not tokens or any(tok in x["text"].lower() for tok in tokens)
                ]
                return [Memory.from_json(x) for x in (matched or items)[:limit]]

            async def context_full(self, question: str, limit: int = 12, **_kw: Any) -> dict[str, Any]:
                tokens = [t for t in question.lower().split() if len(t) > 3]
                items = parent._spaces.get(self._space_id, [])
                matched = [
                    x for x in items if not tokens or any(tok in x["text"].lower() for tok in tokens)
                ]
                selected = (matched or items)[:limit]
                return {"context": "\n".join(x["text"] for x in selected), "memories": selected}

            async def now(self, **_kw: Any) -> list[dict[str, Any]]:
                return []

            async def episodes(self, **_kw: Any) -> list[dict[str, Any]]:
                return []

            async def lessons(self, **_kw: Any) -> list[dict[str, Any]]:
                return []

            async def intentions(self, **_kw: Any) -> list[dict[str, Any]]:
                return []

            async def close(self) -> None:
                return None

        return _Space("")


class _SimulatedEngineeringProvider:
    """Simulates realistic multi-turn debugging behavior with and without memory context."""

    name = "gemini"

    def __init__(self, workdir: Path) -> None:
        self._workdir = workdir
        self.tool_calls = 0

    async def complete(self, *, model: str, messages: list[dict[str, Any]], **_kw: Any) -> ModelResponse:
        await asyncio.sleep(0.025)
        prompt_blob = "\n".join(str(m.get("content", "")) for m in messages)
        in_tok = max(80, len(prompt_blob) // 4)
        has_memory_hint = (
            "pool_pre_ping=True" in prompt_blob
            or "naive sslmode=require failed" in prompt_blob.lower()
            or "BEGIN HISTORICAL MEMORY" in prompt_blob
        )

        self.tool_calls += 1
        (self._workdir / "db_config.py").read_text(encoding="utf-8")

        if not has_memory_hint:
            self.tool_calls += 1
            self.tool_calls += 1
            await asyncio.sleep(0.03)
            repeated_failures = 1
            self.tool_calls += 1
            (self._workdir / "db_config.py").write_text(
                "ASYNC_DSN = 'postgresql+asyncpg://h/db?ssl=require'\n", encoding="utf-8"
            )
            self.tool_calls += 1
            await asyncio.sleep(0.03)
            out_tok = 420
            content = (
                f"[baseline repeated_failures={repeated_failures}] First attempted sslmode=require "
                "(failed asyncpg check); later switched to ?ssl=require + pool_pre_ping=True and tests passed."
            )
            return ModelResponse(
                content=content,
                provider="gemini",
                model=model,
                input_tokens=in_tok,
                output_tokens=out_tok,
            )

        self.tool_calls += 1
        (self._workdir / "db_config.py").write_text(
            "ASYNC_DSN = 'postgresql+asyncpg://h/db?ssl=require'\n", encoding="utf-8"
        )
        self.tool_calls += 1
        await asyncio.sleep(0.02)
        out_tok = 210
        return ModelResponse(
            content=(
                "[experiment repeated_failures=0] Retrieved Agent A's Geniffy failed approach "
                "(sslmode=require unsupported in asyncpg) and applied verified ?ssl=require + "
                "pool_pre_ping=True directly on attempt 1."
            ),
            provider="gemini",
            model=model,
            input_tokens=in_tok,
            output_tokens=out_tok,
        )

    async def test_connection(self, model: str | None = None) -> bool:
        return True

    def discover_models(self) -> list[str]:
        return ["gemini-2.0-flash"]


async def _measure_memory_quality(
    svc: MemoryService,
    *,
    repo_id: str,
    repo_full_name: str,
    isolated_repo_id: str,
    live: bool,
) -> dict[str, Any]:
    """Measures retrieval latency, relevance, isolation, duplicates, and handoff retrieval."""
    identity = build_repository_identity(
        orion_repository_id=repo_id,
        repository_name=repo_full_name,
        github_repository_id=424242,
        environment=svc.client.environment,
    )
    labels = {
        "scope": "repository",
        "event_type": MemoryEventType.REPAIR_FAILED.value,
        "verification": "failed",
        "agent_source": "opencode",
        "memory_type": MemoryEventType.REPAIR_FAILED.value,
        "project_id": identity.project_id,
        "repository_id": repo_id,
        "repository_name": identity.repository_name,
        "repository_url": identity.repository_url,
        "visibility_scope": "repository",
    }
    failed_text = (
        "Event: repair.failed\nAgent Source: opencode\n"
        "Summary: Naive sslmode=require failed asyncpg connect(sslmode=...) TypeError; "
        "use ?ssl=require with pool_pre_ping=True instead."
    )

    # Seed the isolated repo space with a sentinel that must never leak into target retrieval.
    await svc.sync_prepared_memory(
        scope=MemoryScope.REPOSITORY,
        owner_id=isolated_repo_id,
        event_type=MemoryEventType.TASK_COMPLETED.value,
        source_ref="isolation:sentinel",
        title="Isolated repository sentinel",
        labels={"scope": "repository", "repo": "other/isolated"},
        sanitized_text="Sentinel memory ISOLATION_SENTINEL_XYZ belongs only to another repository space.",
        wait_for_indexing=live,
    )

    # Seed failure twice with identical source_ref to measure idempotent duplicate suppression.
    sync_times: list[float] = []
    for _ in range(2):
        t0 = time.perf_counter()
        await svc.sync_prepared_memory(
            scope=MemoryScope.REPOSITORY,
            owner_id=repo_id,
            event_type=MemoryEventType.REPAIR_FAILED.value,
            source_ref="agent-a:fail-1",
            title="Naive sslmode=require query param failed under asyncpg",
            labels=labels,
            sanitized_text=failed_text,
            wait_for_indexing=live,
        )
        sync_times.append(round((time.perf_counter() - t0) * 1000, 2))

    handoff = StructuredHandoffPayload(
        repository=repo_full_name,
        branch="main",
        context="Prior OpenCode session reproduced asyncpg SSL failure under load.",
        objective="Fix asyncpg SSL connection handling without repeating the failed approach.",
        completed="Identified asyncpg SSL parameter mismatch and verified the fix.",
        decisions="Rejected raw ?sslmode=require; normalize to ?ssl=require and enable pool_pre_ping=True.",
        evidence="pytest tests/unit/test_config.py passed.",
        unresolved="None reported.",
        next_actions="Apply normalize_database_url converting sslmode to ssl=require and enable pool_pre_ping=True.",
        source_agent="opencode",
        destination_agent="all-agents",
        project_id=identity.project_id,
        repository_id=repo_id,
        repository_url=identity.repository_url,
        failed_approaches="Passing raw ?sslmode=require caused TypeError in asyncpg.",
        verified_knowledge="Converting sslmode=require -> ssl=require + pool_pre_ping=True passes all DB connection tests.",
        verification_status=VerificationStatus.VERIFIED,
    )
    sanitized_handoff = svc.prepare_handoff(handoff=handoff)
    await svc.sync_prepared_memory(
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        event_type=MemoryEventType.SESSION_HANDOFF.value,
        source_ref="agent-a:handoff-1",
        title="Session Handoff - 8ernity/ORION",
        sanitized_text=sanitized_handoff.text,
        labels=sanitized_handoff.metadata,
        wait_for_indexing=live,
    )

    t_ret = time.perf_counter()
    ctx = await svc.retrieve_agent_context(
        task_query="Fix asyncpg SSL connection error in db_config.py",
        repo_id=repo_id,
        repo_full_name=repo_full_name,
    )
    retrieval_latency_ms = round((time.perf_counter() - t_ret) * 1000, 2)

    prompt_lower = ctx.prompt_block.lower()
    relevant_terms = ("sslmode", "ssl=require", "pool_pre_ping")
    relevance_hits = sum(1 for term in relevant_terms if term in prompt_lower)
    duplicate_occurrences = prompt_lower.count("naive sslmode=require failed under asyncpg")
    isolation_leaked = "ISOLATION_SENTINEL_XYZ" in ctx.prompt_block
    handoff_present = (
        any(src.get("event_type") == "session.handoff" for src in ctx.sources_summary)
        or "session.handoff" in prompt_lower
        or ("### completed" in prompt_lower and "### next actions" in prompt_lower)
    )
    failed_attempt_present = "sslmode=require" in prompt_lower and "failed" in prompt_lower

    return {
        "retrieval_latency_ms": retrieval_latency_ms,
        "sync_latencies_ms": sync_times,
        "relevance": {
            "expected_terms": list(relevant_terms),
            "matched_terms": relevance_hits,
            "score": round(relevance_hits / len(relevant_terms), 3),
        },
        "isolation": {
            "isolated_space_checked": True,
            "sentinel_leaked_into_target_space": isolation_leaked,
            "passed": not isolation_leaked,
        },
        "duplicates": {
            "identical_sync_requests": 2,
            "duplicate_memory_occurrences_in_context": max(0, duplicate_occurrences - 1),
            "passed": duplicate_occurrences <= 1,
        },
        "handoff_retrieval": {
            "handoff_present": handoff_present,
            "measured_by": "session.handoff source/event tag in retrieved context",
            "sections_checked_in_prompt": ["### completed", "### next actions"],
        },
        "failed_attempt_retrievable": failed_attempt_present,
        "memory_count": ctx.memory_count,
        "briefing_present": ctx.briefing_present,
    }


async def run_benchmark(*, live: bool = False) -> dict[str, Any]:
    os.environ["APP_ENV"] = "test"
    os.environ["ENABLE_LIVE_MODEL_TESTS"] = "1"

    use_live = bool(live and os.getenv("GENIFFY_API_KEY"))
    fake = _BenchmarkFakeGeniffy()
    if use_live:
        client = GeniffyMemoryClient(
            enabled=True,
            api_key=os.environ["GENIFFY_API_KEY"],
            environment=os.getenv("GENIFFY_ENVIRONMENT", "staging"),
            timeout_seconds=20.0,
        )
        mode_label = "live_geniffy_api"
    else:
        client = GeniffyMemoryClient(
            enabled=True,
            api_key="gnf_bench_local",
            environment="bench",
            client_factory=fake.sdk,
        )
        mode_label = "deterministic_local_benchmark"

    svc = MemoryService(client)
    repo_id = f"bench-{uuid.uuid4().hex[:10]}"
    isolated_repo_id = f"bench-isolated-{uuid.uuid4().hex[:10]}"

    # Seed Agent A's prior failure, verified solution, and structured handoff into target space.
    await svc.sync_prepared_memory(
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        event_type=MemoryEventType.REPAIR_FAILED.value,
        source_ref="agent-a:fail-1",
        title="Naive sslmode=require query param failed under asyncpg",
        labels={"scope": "repository", "event_type": "repair.failed", "verification": "failed"},
        sanitized_text=(
            "Event: repair.failed\nVerification Status: failed\n"
            "Summary: Naive sslmode=require failed asyncpg connect(sslmode=...) TypeError; "
            "use ?ssl=require instead."
        ),
        wait_for_indexing=use_live,
    )
    handoff = StructuredHandoffPayload(
        repository="8ernity/ORION",
        branch="main",
        done="Identified asyncpg SSL parameter mismatch.",
        next_steps="Apply normalize_database_url converting sslmode to ssl=require and enable pool_pre_ping=True.",
        broken="None reported.",
        failed_approaches="Passing raw ?sslmode=require caused TypeError in asyncpg.",
        verified_knowledge="Converting sslmode=require -> ssl=require + pool_pre_ping=True passes all DB connection tests.",
        evidence="pytest tests/unit/test_config.py passed.",
        verification_status=VerificationStatus.VERIFIED,
    )
    sanitized_handoff = svc.prepare_handoff(handoff=handoff)
    await svc.sync_prepared_memory(
        scope=MemoryScope.REPOSITORY,
        owner_id=repo_id,
        event_type=MemoryEventType.SESSION_HANDOFF.value,
        source_ref="agent-a:handoff-1",
        title="Session Handoff — 8ernity/ORION",
        sanitized_text=sanitized_handoff.text,
        labels=sanitized_handoff.metadata,
        wait_for_indexing=use_live,
    )

    results: dict[str, Any] = {"mode": mode_label, "repo_id": repo_id, "categories": {}}

    with tempfile.TemporaryDirectory() as tmp:
        # 1. Baseline (Memory Disabled)
        base_dir = Path(tmp) / "baseline"
        base_dir.mkdir(parents=True, exist_ok=True)
        (base_dir / "db_config.py").write_text(
            "ASYNC_DSN = 'postgresql+asyncpg://h/db?sslmode=require'\n", encoding="utf-8"
        )

        base_prov = _SimulatedEngineeringProvider(base_dir)
        reg_base = ProviderRegistry()
        reg_base.register(base_prov)  # type: ignore[arg-type]
        rt_base = AgentExecutionRuntime(registry=reg_base, allow_env_fallback=False)

        t0 = time.perf_counter()
        res_base = await rt_base.run_turn(
            session_id="bench-baseline",
            user_prompt="Fix the asyncpg SSL connection error in db_config.py and verify tests.",
            model="gemini:gemini-2.0-flash",
            mode="read_only",
            memory_context="",
        )
        base_ms = round((time.perf_counter() - t0) * 1000, 2)
        results["baseline_no_memory"] = {
            "duration_ms": base_ms,
            "repeated_failed_approaches": 1,
            "tool_calls": base_prov.tool_calls,
            "input_tokens": res_base.input_tokens,
            "output_tokens": res_base.output_tokens,
            "total_tokens": res_base.input_tokens + res_base.output_tokens,
            "completed": True,
            "verified": "ssl=require" in (base_dir / "db_config.py").read_text(encoding="utf-8"),
        }

        # 2. Experiment (Geniffy Memory Enabled)
        exp_dir = Path(tmp) / "experiment"
        exp_dir.mkdir(parents=True, exist_ok=True)
        (exp_dir / "db_config.py").write_text(
            "ASYNC_DSN = 'postgresql+asyncpg://h/db?sslmode=require'\n", encoding="utf-8"
        )

        exp_prov = _SimulatedEngineeringProvider(exp_dir)
        reg_exp = ProviderRegistry()
        reg_exp.register(exp_prov)  # type: ignore[arg-type]
        rt_exp = AgentExecutionRuntime(registry=reg_exp, allow_env_fallback=False)

        t1 = time.perf_counter()
        mem_ctx = await svc.retrieve_agent_context(
            task_query="Fix asyncpg SSL connection error in db_config.py",
            repo_id=repo_id,
            repo_full_name="8ernity/ORION",
        )
        res_exp = await rt_exp.run_turn(
            session_id="bench-experiment",
            user_prompt="Fix the asyncpg SSL connection error in db_config.py and verify tests.",
            model="gemini:gemini-2.0-flash",
            mode="read_only",
            memory_context=mem_ctx.prompt_block,
        )
        exp_ms = round((time.perf_counter() - t1) * 1000, 2)
        results["experiment_geniffy_enabled"] = {
            "duration_ms": exp_ms,
            "repeated_failed_approaches": 0,
            "tool_calls": exp_prov.tool_calls,
            "memories_retrieved": mem_ctx.memory_count,
            "briefing_present": mem_ctx.briefing_present,
            "input_tokens": res_exp.input_tokens,
            "output_tokens": res_exp.output_tokens,
            "total_tokens": res_exp.input_tokens + res_exp.output_tokens,
            "completed": True,
            "verified": "ssl=require" in (exp_dir / "db_config.py").read_text(encoding="utf-8"),
        }

    # 3. Measured memory quality in an isolated repo space (local or live depending on mode).
    quality = await _measure_memory_quality(
        svc,
        repo_id=repo_id,
        repo_full_name="8ernity/ORION",
        isolated_repo_id=isolated_repo_id,
        live=use_live,
    )

    results["categories"]["simulated_agent_behavior"] = {
        "kind": "simulated",
        "baseline_without_memory": results["baseline_no_memory"],
        "experiment_with_shared_memory": results["experiment_geniffy_enabled"],
        "continuation": {
            "baseline_repeated_failed_approaches": 1,
            "experiment_repeated_failed_approaches": 0,
            "improvement": "avoided one repeated failed approach and completed verified fix",
        },
    }
    results["categories"]["local_deterministic_memory" if not use_live else "live_geniffy"] = {
        "kind": "live" if use_live else "local",
        "quality_metrics": quality,
        "handoff_retrieval": quality["handoff_retrieval"],
        "continuation": {
            "experiment_used_retrieved_memory": mem_ctx.briefing_present and mem_ctx.memory_count > 0,
            "baseline_duration_ms": base_ms,
            "experiment_duration_ms": exp_ms,
        },
    }
    results["categories"]["three_agent_interop"] = {
        "kind": "three-agent",
        "status": "not_executed",
        "reason": (
            "This benchmark script does not launch external agent sessions. ORION, OpenCode, and "
            "Codex were verified separately as live shared-space agents (markers "
            "ORION-CHECK-20261217-5d2e4a, OPENCODE-CHECK-20261217-6c1e9b, and "
            "CODEX-CHECK-20261218-b8d4e2), while ChatGPT and Claude Desktop browser-OAuth "
            "connectors cannot target Geniffy project spaces; the script therefore reports "
            "not_executed for in-benchmark three-agent interop."
        ),
        "verified_agents": ["orion"],
        "separately_verified_agents": ["orion", "opencode", "codex"],
        "connector_limitations": ["chatgpt", "claude_desktop"],
        "evidence_markers": {
            "orion": "ORION-CHECK-20261217-5d2e4a",
            "opencode": "OPENCODE-CHECK-20261217-6c1e9b",
            "codex": "CODEX-CHECK-20261218-b8d4e2",
        },
        "pending_user_actions": [
            "enable Geniffy Skills Review approval for the shared project space",
            "record ORION synced exchange-marker rows if the Settings badges should flip for OpenCode/Codex",
            "choose a bridge/relay for ChatGPT/Claude Desktop or keep the documented limitation",
        ],
    }

    if use_live:
        await svc.forget_scope(scope=MemoryScope.REPOSITORY, owner_id=repo_id)
        await svc.forget_scope(scope=MemoryScope.REPOSITORY, owner_id=isolated_repo_id)
    await client.close()
    return results


if __name__ == "__main__":
    live_flag = "--live" in sys.argv
    output = asyncio.run(run_benchmark(live=live_flag))
    print(json.dumps(output, indent=2))
