# Geniffy Integration Architecture (PS-05: Shared Memory for Coding Agents)

ORION integrates **Geniffy** (`geniffy==0.8.0`) as its persistent semantic engineering memory layer while keeping **PostgreSQL** as the authoritative operational source of truth.

---

## 1. Component Architecture & File Map

| Layer | Purpose | Implementation |
|---|---|---|
| **Geniffy SDK Client** | Async SDK wrapper over `AsyncGeniffy` with circuit breaker, timeouts, `.me()`, `.usage()`, `.briefing()`, `.briefing_full()`, `.context_full()`, `.search()`, `.ask()`, `.memories.{add,get,list,correct,delete}`, `.sources.wait()`, `.export()`, and `.forget_space()`. | [services/memory/src/orion_memory/client.py](../services/memory/src/orion_memory/client.py) |
| **Memory Service** | Three-scope retrieval priority (`Repository > Workspace > User`), structured handoff rendering, failed/verified classification, and highlight extraction. | [services/memory/src/orion_memory/service.py](../services/memory/src/orion_memory/service.py) |
| **Identifiers & Isolation** | Backend-generated, tenant-isolated space IDs (`[env_]user_<id>`, `[env_]workspace_<id>`, `[env_]repository_<id>`) and idempotent source IDs. | [services/memory/src/orion_memory/identifiers.py](../services/memory/src/orion_memory/identifiers.py) |
| **Sanitization** | Outbound redaction of GitHub/Geniffy/LLM/cloud keys, PEM private keys, DB DSNs, cookies, auth headers, `.env` dumps, and raw file dumps prior to queueing and prior to SDK upload. | [services/memory/src/orion_memory/sanitization.py](../services/memory/src/orion_memory/sanitization.py) |
| **Classification & Handoffs** | Enforces strict separation across `VERIFIED`, `FAILED` (`REPAIR_FAILED`), `UNVERIFIED`, and `HISTORICAL`, plus 7-section `SESSION_HANDOFF` documents. | [services/memory/src/orion_memory/classification.py](../services/memory/src/orion_memory/classification.py), [ingestion.py](../services/memory/src/orion_memory/ingestion.py) |
| **Prompt Injection Defense** | Directive filtering + `=== BEGIN HISTORICAL MEMORY (UNTRUSTED PAST CONTEXT) ===` wrappers so stored notes never override policies or live code checks. | [services/memory/src/orion_memory/retrieval.py](../services/memory/src/orion_memory/retrieval.py) |
| **PostgreSQL Store & Transactional Outbox** | Live RBAC/membership checks, `memory_configurations`, `memory_sync_events`, `memory_operation_audits`, and outbox enqueueing. | [services/api/src/orion_api/services/memory_store.py](../services/api/src/orion_api/services/memory_store.py) |
| **REST API** | Settings, inspection, search, item detail (`fetch`), grounded `ask`, correction, forget, export, handoff, sync retry, and cross-agent demo endpoints. | [services/api/src/orion_api/routes/memory.py](../services/api/src/orion_api/routes/memory.py) |
| **Agent Retrieval & Ingestion** | Provider-independent pre-turn retrieval (`_retrieve_session_memory_context`, `OrchestrationEngine.run_workflow`), provenance tracking (`verification_json.geniffy_memory`), and post-turn classification. | [services/api/src/orion_api/routes/sessions.py](../services/api/src/orion_api/routes/sessions.py), [services/orchestrator/src/orion_orchestrator/engine.py](../services/orchestrator/src/orion_orchestrator/engine.py), [agent_runtime.py](../services/orchestrator/src/orion_orchestrator/agent_runtime.py) |
| **Async Sync Workers** | Celery (`orion.sync_memory`) and embedded local desktop worker draining due `memory_sync_events` with exponential backoff and dead-lettering. | [services/worker/src/orion_worker/tasks.py](../services/worker/src/orion_worker/tasks.py), [embedded.py](../services/worker/src/orion_worker/embedded.py) |
| **Settings & Chat Provenance UI** | **Settings -> Memory & Context** dashboard + chat message provenance badge clearly separating Geniffy memory from Postgres conversation history. | [apps/web/src/components/settings/pages/MemorySettings.tsx](../apps/web/src/components/settings/pages/MemorySettings.tsx), [ConversationMessage.tsx](../apps/web/src/components/chat/ConversationMessage.tsx) |

---

## 2. Responsibility Boundary

- **PostgreSQL (Authoritative):** Users, workspaces, memberships, GitHub installations, repositories, sessions, tasks, approvals, PR state, memory scope settings, outbox sync queue, and audit logs.
- **Geniffy (Semantic Engineering Memory):** Long-term engineering briefings, failed repair approaches, verified fixes with test evidence, architectural decisions, and cross-agent session handoffs.
- **Honest Failure Handling:** When Geniffy is unavailable or disabled, ORION never pretends historical memory was loaded: assistant responses tag `geniffy_memory.degraded = true` with a visible UI notice, and failed syncs stay queued cleanly in `memory_sync_events`.

---

## 3. Enabling Geniffy Review (Account Quality Control)

Geniffy Review lets an operator approve newly extracted memories/skills in a shared project space before other agents consume them:

1. Sign in to the Geniffy web dashboard and open your shared ORION project space (e.g. `staging_repository_<repo_id>`).
2. Under **Space Settings / Review**, enable **Review before shared reuse** for the project space.
3. Combine ORION's **Memory Approval Policy** (`auto_verified_only` in **Settings -> Memory & Context**) with Geniffy Review so failed/unverified notes stay cleanly separated from verified fixes.
4. Use **Correct** (`PATCH /api/v1/memory/{scope}/items/{id}`) or **Delete** (`DELETE /api/v1/memory/{scope}/items/{id}`) in ORION Settings to curate project knowledge with full audit logging.
