# Geniffy Integration Architecture (PS-05: Shared Memory for Coding Agents)

ORION integrates **Geniffy** (`geniffy==0.8.0`) as its shared semantic engineering memory layer while keeping **PostgreSQL** as the authoritative operational source of truth.

This document describes the implemented architecture, canonical project identity, unified metadata, security model, truthful interoperability reporting, and verification status. For setup and demo runbooks see [GENIFFY_MCP_SETUP.md](GENIFFY_MCP_SETUP.md) and [BUILDATHON_DEMO.md](BUILDATHON_DEMO.md).

---

## 1. Architecture

```mermaid
flowchart LR
    subgraph Agents["Coding / Engineering Agents"]
        OC["OpenCode<br/>(Geniffy plugin + geniffy-orion MCP)"]
        CX["Codex Desktop/CLI<br/>(geniffy-orion MCP)"]
        CG["ChatGPT / Claude Desktop<br/>(browser OAuth, personal memory only)"]
        OR["ORION<br/>(SDK memory service)"]
    end

    subgraph ORION["ORION Backend"]
        API["REST API<br/>routes/memory.py"]
        AUTH["RBAC / workspace membership<br/>authorize_scope()"]
        ID["Canonical Identity<br/>identifiers.py"]
        ING["Classify + Sanitize + Render<br/>ingestion.py / sanitization.py"]
        OUT["Durable Outbox<br/>memory_sync_events"]
        RET["Bounded Retrieval<br/>retrieval.py"]
        DB[("PostgreSQL<br/>authoritative state")]
    end

    GEN["Geniffy Shared Project Space<br/>[env_]repository_&lt;repo-id&gt;"]

    OC -->|MCP read/write| GEN
    CX -->|MCP read/write| GEN
    CG -.->|OAuth cannot target project space| GEN
    OR --> API
    API --> AUTH --> DB
    API --> ID --> ING --> OUT -->|Celery / inline dispatch| GEN
    GEN -->|briefing / context / search| RET --> API
    OUT <--> DB
    API <--> DB
```

### Component Map

| Layer | Purpose | Implementation |
|---|---|---|
| **Geniffy SDK Client** | Async wrapper over `AsyncGeniffy` with circuit breaker, timeouts, `.me()`, `.usage()`, `.briefing()`, `.context_full()`, `.search()`, `.ask()`, `.memories.{add,get,list,correct,delete}`, `.sources.{list,wait}()`, `.export()`, `.forget_space()`, plus `session().save()`, `changes()`, and `files.{put,get,list}`. | [client.py](../services/memory/src/orion_memory/client.py) |
| **Memory Service** | Three-scope retrieval priority (`Repository > Workspace > User`), structured handoffs, failure/verified classification, exchange markers, session save, files, changes. | [service.py](../services/memory/src/orion_memory/service.py) |
| **Canonical Identity** | Server-derived Geniffy space IDs, normalized repository names/URLs, stable project ID, explicit space mapping, idempotency keys. | [identifiers.py](../services/memory/src/orion_memory/identifiers.py) |
| **Unified Metadata** | One `EngineeringMemoryMetadata` model mapped only to Geniffy-supported string labels; legacy inputs normalized. | [schemas.py](../services/memory/src/orion_memory/schemas.py) |
| **Ingestion & Classification** | `VERIFIED` / `FAILED` / `UNVERIFIED` / `HISTORICAL`, `EXCHANGE_MARKER`, canonical 7-section handoff renderer with backward-compatible legacy headings. | [classification.py](../services/memory/src/orion_memory/classification.py), [ingestion.py](../services/memory/src/orion_memory/ingestion.py) |
| **Sanitization & Trust Boundary** | Redacts GitHub/Geniffy/LLM/cloud keys, PEM keys, DSNs, cookies, auth headers, `.env` dumps; treats retrieved memory as untrusted historical context. | [sanitization.py](../services/memory/src/orion_memory/sanitization.py), [retrieval.py](../services/memory/src/orion_memory/retrieval.py) |
| **PostgreSQL Store & Durable Outbox** | Live RBAC/membership checks, `memory_configurations`, `memory_sync_events`, `memory_operation_audits`, idempotency, retry/dead-letter queueing. | [memory_store.py](../services/api/src/orion_api/services/memory_store.py) |
| **REST API** | Status/identity/interoperability, inspection, search, detail (`fetch`), grounded `ask`, correct, forget, export, handoff, exchange markers, session save, sync retry, demos. | [memory.py](../services/api/src/orion_api/routes/memory.py) |
| **Agent Hooks** | Pre-turn retrieval, post-turn capture, session handoff distillation and retrieval source metadata. | [sessions.py](../services/api/src/orion_api/routes/sessions.py), [engine.py](../services/orchestrator/src/orion_orchestrator/engine.py) |
| **Async Workers** | Celery (`orion.sync_memory`) and embedded desktop worker draining due outbox events with backoff/dead-letter. | [tasks.py](../services/worker/src/orion_worker/tasks.py), [embedded.py](../services/worker/src/orion_worker/embedded.py) |
| **Settings & Provenance UI** | Shows connection health, active project space, per-agent interoperability truthfully, provenance labels on memories, canonical handoff fields. | [MemorySettings.tsx](../apps/web/src/components/settings/pages/MemorySettings.tsx), [api-client.ts](../apps/web/src/lib/api-client.ts), [settings.ts](../apps/web/src/types/settings.ts) |

---

## 2. Canonical Project / Repository Identity

Identity is built exclusively on the server; client-supplied space IDs are never accepted.

| Field | Rule |
|---|---|
| `repository_name` | Normalized `owner/repo` from name, HTTPS URL, or SSH remote (`git@github.com:owner/repo.git` -> `owner/repo`). |
| `repository_url` | Normalized `https://github.com/owner/repo` without credentials, query strings, or trailing `.git`/slash. |
| `project_id` | `orion-project-<16 hex>` derived from `sha256("github:<github_repository_id>")` when the immutable GitHub repo ID is known; falls back to ORION repo ID, then normalized name. Stable across workspace moves and URL formatting changes. |
| `repository_id` | ORION PostgreSQL `repositories.id`. |
| `github_repository_id` | Immutable GitHub repository ID (string) when available. |
| `geniffy_space_id` | Deterministic `build_space_id(scope, owner_id, environment)`: `[env_]user_<id>`, `[env_]workspace_<id>`, `[env_]repository_<id>` (production has no env prefix). Server stores the resolved mapping in `memory_configurations.space_id` and snapshots identity in `config_json.project_identity`. |
| `environment` | Applied as a non-production space prefix to isolate staging from production. |
| `visibility_scope` | `user`, `workspace`, `repository`, or `shared_project`; defaults by scope and is written into labels. |

The mapping is explicit: `GET /api/v1/memory/status?repo_id=<id>` returns `project_identity` and `active_project_space`. External agents must target the same project space (see [GENIFFY_MCP_SETUP.md](GENIFFY_MCP_SETUP.md)).

### Tenant / Scope Isolation

- `authorize_scope()` verifies the authenticated user's workspace membership and repository ownership before any read/write.
- Unauthorized cross-workspace handoff, exchange marker, session save, and inspection requests return `403`.
- Memory retrieval runs only against the authorized scope spaces and wraps retrieved notes as untrusted historical context.

---

## 3. Unified Memory Metadata

`EngineeringMemoryMetadata` standardizes provenance. Every field is validated/normalized and mapped only to Geniffy-supported string labels (labels are also sanitized before upload).

| Canonical field | Geniffy label | Notes |
|---|---|---|
| `project_id` | `project_id` | Canonical ORION project ID. |
| `repository_id` | `repository_id` | ORION repo ID. |
| `repository_name` | `repository_name` | Normalized `owner/repo`. |
| `repository_url` | `repository_url` | Normalized HTTPS URL. |
| `branch` | `branch` | Trimmed branch. |
| `commit_sha` | `commit_sha` (and legacy `commit` short SHA) | Bounded. |
| `agent_source` | `agent_source` | `orion` (default), `opencode`, `codex`, `chatgpt`. Unknown values normalize safely to `orion`. |
| `memory_type` | `memory_type` | Defaults to the event type; exchange markers use `exchange.marker`. |
| `created_at` | `created_at` | UTC ISO timestamp; preserved in document and labels. |
| `task_id` | `task_id` | Optional task linkage. |
| `session_id` | `session_id` | Optional session linkage. |
| `confidence` | `confidence` | Derived by classification. |
| `verification_status` | `verification_status` (and legacy `verification`) | `verified`, `failed`, `unverified`, `historical`. |
| `related_memory_ids` | `related_memory_ids` | Comma-joined, capped. |
| `visibility_scope` | `visibility_scope` | Scope marker. |
| destination/source handoff | `destination_agent`, `source_agent` | Added for 7-section handoffs. |
| exchange marker | `exchange_marker`, `destination_agent` | Added for `POST /api/v1/memory/exchange`. |

The rendered memory document repeats repository, URL, project ID, repository ID, branch, agent source, visibility scope, task/session IDs, verification status, commit, related IDs, title, summary, root cause, resolution, verification evidence, and timestamp. Retrieved items show provenance as `[kind | event_type | VERIFICATION | agent=<agent_source>]` and expose `agent_source` in source summaries.

---

## 4. Memory Capture, Handoffs & Outbox

### Pre-task retrieval and post-task capture

- `retrieve_agent_context()` calls Geniffy `briefing()`, `context_full()`, scoped `search()`, a handoff cue search, and optional timeline digest across authorized scopes.
- Prompt context is bounded, deduplicated, wrapped in `=== BEGIN HISTORICAL MEMORY (UNTRUSTED PAST CONTEXT) ===` and filters instruction-override lines.
- Failed attempts (`repair.failed`), verified fixes, decisions, and handoffs are retrievable in fresh sessions.
- The duplicate timeline block bug in `retrieval.py` was removed.

### Seven-section handoffs (backward compatible)

Canonical handoff fields: `context`, `objective`, `completed`, `decisions`, `evidence`, `unresolved`, `next_actions`, plus `source_agent`, `destination_agent`, `task_id`, `project_id`, `repository_id`, `repository_url`, `branch`, `commit_sha`, `files_changed`, `verified`.

- `StructuredHandoffPayload` and `HandoffCreateRequest` accept canonical fields and normalize legacy `done`, `next_steps`, `broken`, `failed_approaches`, `verified_knowledge` inputs in both directions.
- Rendered documents contain `### Context`, `### Objective`, `### Completed`, `### Decisions`, `### Evidence`, `### Unresolved`, `### Next actions`, followed by a `### Compatibility Fields` block with legacy `### DONE`, `### NEXT`, `### BROKEN`, `### FAILED APPROACHES`, `### VERIFIED KNOWLEDGE`, `### EVIDENCE` and `### REPOSITORY STATE` headings.
- `POST /api/v1/memory/handoff` returns `project_identity`, `source_agent`, `destination_agent`, and the `sections` list.
- `POST /api/v1/memory/exchange` records a unique cross-agent exchange marker (`memory_type=exchange.marker`) into the authorized repository project space; response distinguishes `queued` vs `synced`.
- `POST /api/v1/memory/session/save` persists sanitized session turns via Geniffy `session().save()` into the authorized space (returns `messages_saved`, `status`, `source_id`).
- Additional SDK wrappers: `changes(since)` for incremental sync and `files.{put,get,list}` for project documents.

### Durable outbox / retries

- Every outbound event is classified and sanitized before queueing, keyed by deterministic `idempotency_key`; duplicate events return the existing row.
- `memory_sync_events` statuses (`PENDING`, `PROCESSING`, `SYNCED`, `FAILED`, `DEAD_LETTER`, `AWAITING_APPROVAL`) and `sync_counts` are exposed to the UI. Inline dispatch on routes updates the row and reports `last_error` on failure.
- Failed syncs retry with exponential backoff via Celery (`orion.sync_memory`) or embedded desktop worker; circuit breaker protects retrieval/ingestion from cascading outages.
- Approval policy defaults to `auto_verified_only`; unverified `repair.verified` events are rejected under that policy, while failed-attempt lessons remain capturable.

---

## 5. Security & Trust Model

- **Authorization**: every scope route calls `authorize_scope()` with DB membership checks; no arbitrary space selection.
- **Secrets**: `GENIFFY_API_KEY` is backend-only (account-scoped, can create limited keys), never returned by APIs or UI; `.env`, `.env.local`, and `.mcp.json` (local) are never packaged into distributions. `GENIFFY_PROJECT_MCP_KEY` is a **space-limited key** (key id `761`, bound to `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481`) used by OpenCode's and Codex's `geniffy-orion` MCP servers, stored only in the local user environment. Codex's personal-memory `geniffy@geniffy` plugin is disabled for ORION work and root [AGENTS.md](../AGENTS.md) requires `geniffy-orion` only. Space-limited keys are created with `POST /v1/keys` in one space (see `scripts/create_geniffy_space_key.py`) and refuse every other space with `out_of_scope`; dashboard account-level keys reach every space and must stay server-side. Outbound payloads and labels pass `sanitize_engineering_payload` / `sanitize_text` (GitHub/Geniffy/LLM/cloud tokens, PEM blocks, DSNs, cookies, auth headers, `.env` dumps, raw file dumps).
- **Prompt injection**: retrieved memories are untrusted data inside an explicit boundary header; directive lines are stripped; live repo state must be re-verified.
- **Correction / forget**: existing `PATCH` correct, `DELETE` item, scope forget/export routes enforce authorization and write `memory_operation_audits`; Geniffy corrections keep history.
- **Outdated markers**: classification separates historical/unverified notes; retrieval tags verification status and conflicting notes (`clash` -> `CONFLICTING_NOTE_VERIFY`).
- **Truthfulness**: status never claims a connection or agent linkage that is not verified. The Settings handoff form only reports success when the sync event reaches `SYNCED`; queued or failed events show the real status and keep the form text.
- **Retrieval ranking**: within each authorized scope, retrieved memories are ranked verified-first and newest-first (`created_at`/`said_at`/`learned_at`), so a newer verified implementation is placed before an older PR reference for the same `task_id`. Prompt lines include `task=` and `recorded=` tags; repository scope still outranks workspace, which outranks user.
- **Approval and retry safety**: `POST /api/v1/memory/sync/retry` requires workspace owner/admin role to re-queue or approve workspace/repository events; plain members can only retry their own user-scope events. Explicit event dispatch never re-sends an already `SYNCED` event or bypasses `AWAITING_APPROVAL`.
- **Crash recovery**: events left in `PROCESSING` by an interrupted worker are re-claimed only after a stale timeout (default 900s) so active concurrent workers are not duplicated.

---

## 6. Agent Interoperability Status

`GET /api/v1/memory/status?repo_id=<id>` returns an `interoperability` list. For external agents, ORION merges synced `exchange.marker` rows from its own `memory_sync_events` with live provenance in the active project space (sources carrying an ``agent_source`` label). If the shared-space lookup fails, ORION falls back to its synced markers and never fabricates connectivity. ORION reports:
- **orion**: derived from live SDK health (`connected` only when `health.connected` is true).
- **opencode**: `connected` / `verified: true` when a synced exchange marker with `agent_source=opencode` or a shared-space source labeled `agent_source=opencode` is observed; otherwise `user_action_required`.
- **codex**: `connected` / `verified: true` when a synced exchange marker with `agent_source=codex` or a shared-space source labeled `agent_source=codex` is observed; otherwise `user_action_required`. Codex is configured with `geniffy-orion` and authored shared-space sources with `agent_source=codex`.
- **antigravity** and **kiro**: `connected` / `verified: true` when a synced exchange marker or shared-space source labeled with that agent's `agent_source` is observed; otherwise `user_action_required`.
- **chatgpt**: `blocked_by_external_configuration` until a synced exchange marker or shared-space source with `agent_source=chatgpt` is observed; then `connected` / `verified: true`. Claude Desktop's browser-OAuth connector has the same limitation and is not an ORION agent entry.

**Verified live on 2026-12-17 and 2026-12-18**
- ORION -> Geniffy -> fresh ORION session roundtrip in an isolated disposable space passed (`tests/integration/test_geniffy_live_cross_agent.py`): exchange marker, failed attempt, 7-section handoff, provenance labels, and `session().save()`.
- OpenCode's Geniffy memory tools read/write live for OpenCode's own account memory (marker `OPENCODE-XAGENT-7f3c9a`, saved and found via search).
- OpenCode's shared-space MCP server (`geniffy-orion`, remote URL `https://api.geniffy.com/mcp`, env-based bearer key, `oauth:false`) connected on 2026-12-17 after restarting OpenCode's background service with `GENIFFY_PROJECT_MCP_KEY`. OpenCode wrote marker `OPENCODE-CHECK-20261217-6c1e9b` into the ORION project space `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481` (repo `8ernity/0RI0N.`) via MCP `remember(space=...)`, retrieved it in-session, and ORION's backend SDK `search_memories(space_id=...)` also read it back (`health_connected=True`, 5 matching memories). This verifies **OpenCode -> Geniffy shared project space -> ORION retrieval**.
- **Space-limited key verification (2026-12-17):** Created key id `761` (`ORION OpenCode shared project space`, expires `2027-02-01T00:00:00+00:00`) for the project space and stored it in Windows User env `GENIFFY_PROJECT_MCP_KEY`. ORION SDK `/v1/me` returned `limited: true`, `memory: staging_repository_31ff31c9-...`; MCP `initialize` returned HTTP 200; MCP `tools/call search` with no `space` argument returned the OpenCode project-space marker; naming another repository space returned `isError: true` with the limitation message; SDK access to another space raised `AuthenticationError` / `out_of_scope`.
- **ORION -> OpenCode verification (2026-12-17):** ORION's backend SDK wrote marker `ORION-CHECK-20261217-5d2e4a` (`source:f74046e2ab5e4d7e89eb7d8885ce0349`, labels `agent_source=orion`, `memory_type=exchange.marker`, `destination_agent=opencode`) into the project space; OpenCode's `geniffy-orion.search` returned it. This verifies **ORION -> Geniffy shared project space -> OpenCode retrieval**.
- ORION's `interoperability[opencode]` badge becomes `connected` / `verified: true` from the shared-space source provenance (`agent_source=opencode`) or from a synced `exchange.marker` row with `agent_source=opencode`; direct MCP writes without an `agent_source` label cannot be attributed and do not flip the badge.
- **Codex setup and verification (2026-12-18):** Codex Desktop/CLI (CLI `0.157.1`) is configured with a `geniffy-orion` remote MCP server using `bearer_token_env_var = "GENIFFY_PROJECT_MCP_KEY"`, and its personal `geniffy@geniffy` plugin is disabled in `%USERPROFILE%\.codex\config.toml`; root [AGENTS.md](../AGENTS.md) requires `geniffy-orion` only for ORION work. Codex wrote marker `CODEX-CHECK-20261218-b8d4e2` via `geniffy-orion.remember` with no `space` argument, Codex Desktop read it back from ORION's Geniffy memory for `8ernity/0RI0N.`, and ORION's backend SDK independently found it in `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481`. A fresh Codex CLI session also retrieved ORION marker `ORION-CHECK-20261217-5d2e4a` and OpenCode marker `OPENCODE-CHECK-20261217-6c1e9b` via `geniffy-orion.search`. This verifies **Codex -> Geniffy shared project space -> ORION/Codex retrieval**, **ORION -> Codex**, and **OpenCode -> Codex**. The earlier `CODEX-CHECK-20261218-a7c3f1` was written with a stale account-level key and is not project-space evidence.
- ORION's `interoperability[codex]` badge likewise becomes `connected` / `verified: true` from the shared-space source provenance (`agent_source=codex`) or from a synced ORION `exchange.marker` row with `agent_source=codex`.
- ChatGPT's official Geniffy plugin is connected on this machine on 2026-12-17 (Developer mode plugin -> `https://api.geniffy.com/mcp`, account "Arpan's Geniffy account"), but it remains **blocked by Geniffy connector limitation** for the shared project space: browser-OAuth MCP connections reach only the owner's own memory, and the plugin's tool schemas expose no `space` argument. Claude Desktop's custom connector uses the same OAuth model and has the same limitation; Claude Code CLI was not installed and needs paid Claude/Anthropic billing, so Codex was chosen as the third agent. ChatGPT cannot directly read or write `staging_repository_31ff31c9-...`; see GENIFFY_MCP_SETUP section 4. **Live proof:** ChatGPT's `CHATGPT-CHECK-20261217-b84f3d` write landed in account-level own memory (source `source:13f4d8bc73c8486295e96bafd13dc32c`) and is absent from the ORION project space. The verified three-agent shared-space path is ORION ↔ OpenCode ↔ Codex; ChatGPT/Claude Desktop are not claimed in shared-space interoperability.

## Six-Direction Exchange Matrix (ORION ↔ OpenCode ↔ Codex)

| Source -> Destination | Channel | Status |
|---|---|---|
| ORION -> OpenCode | Geniffy shared project space | **Live-verified at the memory layer** — ORION backend SDK wrote marker `ORION-CHECK-20261217-5d2e4a` (`source:f74046e2...`) into `staging_repository_31ff31c9-...`; OpenCode MCP search retrieved it. ORION status badge uses live SDK health for ORION itself |
| OpenCode -> ORION | Geniffy shared project space / ORION repository inspection | **Live-verified at the memory layer** — marker `OPENCODE-CHECK-20261217-6c1e9b` written by OpenCode MCP into `staging_repository_31ff31c9-...` was retrieved by ORION's SDK; ORION status badge derives connectivity from shared-space `agent_source` provenance plus synced exchange-marker rows |
| ORION -> Codex | Geniffy shared project space | **Live-verified at the memory layer** — fresh Codex CLI used `geniffy-orion.search` to retrieve marker `ORION-CHECK-20261217-5d2e4a` from `staging_repository_31ff31c9-...` |
| Codex -> ORION | Geniffy shared project space / ORION SDK retrieval | **Live-verified at the memory layer** — Codex wrote marker `CODEX-CHECK-20261218-b8d4e2` via `geniffy-orion.remember` (no `space` arg), read it back in Codex Desktop, and ORION's backend SDK independently found it in `staging_repository_31ff31c9-...`; the project space also carries a source labeled `agent_source=codex`. ORION status badge derives connectivity from shared-space `agent_source` provenance plus synced exchange-marker rows |
| OpenCode -> Codex | Geniffy shared project space | **Live-verified at the memory layer** — fresh Codex CLI retrieved OpenCode marker `OPENCODE-CHECK-20261217-6c1e9b` via `geniffy-orion.search` |
| Codex -> OpenCode | Geniffy shared project space | **Written to the shared space; fresh OpenCode read not separately recorded** — Codex marker `CODEX-CHECK-20261218-b8d4e2` is in `staging_repository_31ff31c9-...`, the same space OpenCode's `geniffy-orion` MCP is bound to; ORION SDK read it back |

**Blocked external connectors (not in the matrix above):** ChatGPT's official plugin and Claude Desktop's custom connector use browser OAuth, which reaches only the owner's own memory and exposes no `space` argument; they cannot target the ORION project space without an explicit bridge/relay.

**Live-verified internal direction:** ORION -> Geniffy -> fresh ORION session (exchange marker, failed attempt, 7-section handoff, session save) passed against hosted Geniffy in an isolated disposable space. **ORION -> Geniffy shared project space -> OpenCode retrieval** passed live with marker `ORION-CHECK-20261217-5d2e4a`, and **OpenCode -> Geniffy shared project space -> ORION retrieval** passed live with marker `OPENCODE-CHECK-20261217-6c1e9b`, both in `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481`. **Codex** wrote and read back marker `CODEX-CHECK-20261218-b8d4e2` in the same space, ORION's SDK found it, and Codex retrieved both the ORION and OpenCode markers. ChatGPT/Claude Desktop directions remain blocked by the browser-OAuth connector limitation until an explicit bridge/relay is implemented and verified.

See [BUILDATHON_DEMO.md](BUILDATHON_DEMO.md) for the three-agent exchange matrix and exact verification procedures.

---

## 7. Limitations & Troubleshooting

- **External agent spaces**: OpenCode and Codex each use a space-limited key bound to the ORION project space, so they cannot read or write other spaces; Codex's personal-memory Geniffy plugin is disabled and root [AGENTS.md](../AGENTS.md) requires `geniffy-orion` only for ORION work. ChatGPT's and Claude Desktop's browser-OAuth connectors can reach only the owner's personal memory and expose no `space` argument, so they cannot target the project space; ORION cannot configure or verify those account settings from this repository.
- **Skills Review**: whether a person must approve learned skills before agents use them is a Geniffy dashboard setting (`Skills -> Review`, "Approve before agents use them"); it is a required user action for PS-05 and is not verifiable from repository code.
- **Indexing latency**: live Geniffy sync roundtrips varied from ~1.4s to ~24s in benchmark runs; retrieval waits as configured (`wait_for_indexing`) and outbox retries when unavailable.
- **Geniffy unavailable**: retrieval returns degraded context and responses tag `geniffy_memory.degraded = true`; writes remain queued; ORION never fabricates memory hits.
- **Space deletion**: `forget_scope` is destructive; tests run only against disposable isolated spaces with cleanup in `finally`.
