# ORION Buildathon Demo & Benchmark Guide (PS-05)

This guide is the reproducible demo, verification, and benchmark runbook for ORION's shared-memory implementation. Related docs: [GENIFFY_INTEGRATION.md](GENIFFY_INTEGRATION.md) (architecture/security) and [GENIFFY_MCP_SETUP.md](GENIFFY_MCP_SETUP.md) (external agent setup).

---

## 1. Verified Architecture (Demo View)

```mermaid
flowchart LR
    OC["OpenCode<br/>Geniffy plugin + geniffy-orion MCP"] -->|read / write| GS["Geniffy Shared Project Space<br/>staging_repository_&lt;repo-id&gt;"]
    CX["Codex Desktop/CLI<br/>geniffy-orion MCP"] -->|read / write| GS
    CG["ChatGPT / Claude Desktop<br/>browser OAuth (personal memory only)"] -.->|blocked for project spaces| GS
    OR["ORION agents & UI"] --> API["ORION API<br/>RBAC + canonical identity"]
    API -->|classified, sanitized, idempotent outbox| GS
    GS -->|briefing / context / search| API
    API <--> PG[("PostgreSQL<br/>authoritative state")]
```

**Implemented in ORION:** canonical project/repository identity, explicit Geniffy space mapping, unified metadata labels, sanitization, 7-section handoffs, exchange markers, session save, durable outbox, truthful status/interoperability, Settings UI, and opt-in live tests.

**User-configured externally:** **OpenCode** and **Codex Desktop/CLI** are configured on this machine with a **space-limited per-teammate key** in `GENIFFY_PROJECT_MCP_KEY` (key id 761, bound to `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481`) and a `geniffy-orion` MCP server; the limited key refuses any other space with `out_of_scope` (live verified). Codex's personal-memory `geniffy@geniffy` plugin is disabled and root [AGENTS.md](../AGENTS.md) requires `geniffy-orion` only for ORION work. The three-agent shared-space path is live-verified at the memory layer: OpenCode wrote marker `OPENCODE-CHECK-20261217-6c1e9b` read by ORION's SDK and Codex; ORION wrote marker `ORION-CHECK-20261217-5d2e4a` read by OpenCode and Codex; Codex wrote marker `CODEX-CHECK-20261218-b8d4e2` (no `space` arg), read it back in Codex Desktop, and ORION's SDK independently found it in the project space. ChatGPT's official Geniffy plugin is connected via browser OAuth, and Claude Desktop's custom connector uses the same model; OAuth connections reach only the owner's own memory and expose no `space` argument, so they cannot directly target the repository project space without an explicit bridge/relay. ORION never reports external agents as connected without a synced exchange marker in its repository sync events. Geniffy dashboard keys are account-level; per-teammate space-limited keys are created via `POST /v1/keys` (`scripts/create_geniffy_space_key.py`).

---

## 2. Reproducible Demo Scenario

### Prerequisites
```env
GENIFFY_ENABLED=true
GENIFFY_API_KEY=<backend Geniffy key>
GENIFFY_ENVIRONMENT=staging
```
1. Start the ORION backend/worker stack (e.g. `start.bat` or your usual dev command).
2. Confirm live health:
   - `GET /api/v1/memory/status?repo_id=<REPO_UUID>` returns `connected: true`, `project_identity`, `active_project_space`, and `interoperability` with `orion: connected`.
3. Open **Settings -> Memory & Context** and select the repository. The dashboard shows the Geniffy engine status, active project space, project identity, queue counts, and per-agent interoperability badges.

### Demo flow (5–7 minutes)
1. **Identity & connection** — Show Settings -> Memory & Context: connected status, `project_identity` (`project_id`, normalized repo URL, GitHub repo ID), `active_project_space`. Explain mapping is server-derived and isolated per environment/scope.
2. **Pre-task retrieval** — Start a fresh ORION session and inspect the memory context injection. Show repository briefing, failed attempt, verified fix and provenance tags (`agent=...`), bounded inside the untrusted-memory header.
3. **Structured handoff** — Submit a handoff (UI or `POST /api/v1/memory/handoff`) with all seven canonical fields (`context`, `objective`, `completed`, `decisions`, `evidence`, `unresolved`, `next_actions`) and source/destination agents. Show response `status: SYNCED`, `sections` list, and `project_identity`.
4. **Cross-agent exchange marker** — `POST /api/v1/memory/exchange` with a unique marker and `agent_source: "opencode"` or `"codex"` (the old `"chatgpt"` option remains for ORION-side plumbing/tests only). Show the status returns `queued`/`synced` truthfully; inspect repository memory to show labels (`agent_source`, `memory_type`, `project_id`, `destination_agent`, `visibility_scope`).
5. **Fresh-session retrieval** — Open a brand-new ORION session (no reused conversation history) and ask for the task / handoff. Show the marker and failed approach are retrieved solely from Geniffy. `GET /api/v1/memory/status` now shows that agent `connected` / `verified: true` if its synced ORION exchange-marker row exists (OpenCode/Codex direct MCP writes are visible to SDK retrieval but do not create that row by themselves).
6. **Orion cross-agent demo endpoint** — `POST /api/v1/memory/demo/cross-agent` (maintainer/admin): Agent A writes failed attempt + verified fix + 7-section handoff to Geniffy, waits for indexing, and Agent B retrieves from a fresh session. Returns 503 if Geniffy is unavailable — never fakes continuity.
7. **Outbox & failure tolerance** — Show `sync_counts` (`pending`, `failed`, `dead_letter`, `synced`, `awaiting_approval`). Simulate/observe outage handling: failed sync remains queued with `last_error`, retrieval degrades visibly rather than claiming success.
8. **External agent proof** — Show markers written by OpenCode, Codex, and ORION in the same project space and retrieved by a different agent. On this machine: Codex wrote `CODEX-CHECK-20261218-b8d4e2` with no `space` argument and read it back; Codex retrieved ORION's `ORION-CHECK-20261217-5d2e4a` and OpenCode's `OPENCODE-CHECK-20261217-6c1e9b`; OpenCode retrieved ORION's marker and ORION's SDK read all three. Keep ChatGPT marked `blocked_by_external_configuration` and explain Claude Desktop's same browser-OAuth limitation truthfully.

### API quick reference
| Endpoint | Purpose |
|---|---|
| `GET /api/v1/memory/status?repo_id=<id>` | Health, identity, active space, sync counts, interoperability |
| `POST /api/v1/memory/handoff` | 7-section handoff (legacy fields normalized) |
| `POST /api/v1/memory/exchange` | Unique cross-agent exchange marker |
| `POST /api/v1/memory/session/save` | Persist sanitized session turns via `session().save()` |
| `GET /api/v1/memory/repository?repo_id=<id>&q=<term>` | Inspect/search authorized project space |
| `GET\|PATCH\|DELETE /api/v1/memory/...` | Inspection, correction, forget, export with audit |
| `POST /api/v1/memory/demo/cross-agent` | ORION Agent A -> Geniffy -> fresh Agent B demo |

### 3-minute demo video plan (submission length)

**What the video must prove (rulebook + PS-05 brief):**
- **Rulebook golden rule:** show Geniffy saving and bringing back information in the core flow — not a hello-world call. Show the four steps **in order**: **Save → Return (later session or different agent) → Retrieve → Continue**. Learning can take up to a minute after saving, so pre-save or cut the wait in the edit.
- **PS-05 demo:** **Agent A** hits a bug, tries **two fixes that fail**, and finds the one that works. A **fresh agent in a different tool** gets the same bug, **skips both dead ends**, **applies the working fix**, and a **counter shows what memory saved**.
- **PS-05 must-haves shown or stated on screen:** one shared project space with a **key per teammate limited to that space**; agents **search failed/dead ends before fixing**; a **handoff (done / next / broken)** at session end; **one honest number** (steps, minutes or tokens saved against the same task with memory off).
- **Build it with Geniffy:** show an agent connected over the Geniffy MCP server/plugin (here: OpenCode and Codex via `geniffy-orion` with `GENIFFY_PROJECT_MCP_KEY`); `briefing()` with the task at session start; `correct()` when a fix stops working; and mention Skills -> Review ("Approve before agents use them") as the human approval gate.
- **Truthfulness:** the one number below is **simulated** (deterministic test provider, memory off 5 tool calls vs on 3 = **-40% tool calls**). Label it **simulated** on screen; never present it as a live LLM measurement. Live Geniffy relevance/latency numbers are separate measurements. Also state clearly that only memories/handoffs/markers/sanitized transcripts are shared — never full chat history.

**Timed shot list:**
1. **0:00–0:15 Hook, problem & architecture** — agents forget across sessions/tools and retry failed fixes; show the diagram: PostgreSQL authoritative, Geniffy shared semantic layer, ORION ↔ OpenCode ↔ Codex via MCP/SDK; state ChatGPT/Claude Desktop browser-OAuth limitation only if relevant.
2. **0:15–1:00 Save (Agent A)** — show Agent A hitting the real bug, trying **two distinct failing fixes**, then finding the verified working fix. Save both dead ends + the verified fix + the 7-section handoff (`done`, `next`, `broken`) into the shared project space. Show ORION's `queued` → `synced` outbox/provenance labels (`agent_source`, `memory_type`, `project_id`, `destination_agent`, `visibility_scope`), canonical project identity, and active project space in Settings → Memory & Context. If using the prepared live demo endpoint, verify the saved failed-approach text visibly names **both** failed fixes.
3. **1:00–1:20 Return (fresh session / different tool)** — open a brand-new ORION session or switch to another tool (`geniffy-orion` in Codex Desktop/CLI or OpenCode) with zero reused chat history. Show the shared project space and/or `geniffy-orion` using the space-limited key (no `space` argument; other spaces refused `out_of_scope`).
4. **1:20–1:55 Retrieve** — show the fresh agent calling `briefing()` / `search` for the task and getting back the two dead ends, the verified fix, and the handoff from Geniffy (inside the untrusted-memory boundary, with provenance tags). Optionally show cross-agent markers (`CODEX-CHECK-20261218-b8d4e2`, `OPENCODE-CHECK-20261217-6c1e9b`, `ORION-CHECK-20261217-5d2e4a`) as proof the same space is shared across tools.
5. **1:55–2:30 Continue** — show the fresh agent in the different tool **skipping both dead ends**, applying the verified working fix directly, and running real verification (tests pass / `exit_code == 0`); then continue the remaining `next` items from the handoff. This must be a real code/test result, not only a marker lookup.
6. **2:30–2:45 One honest number** — show the memory-off vs memory-on counter for the **same task**: **simulated -40% tool calls** (`5` → `3`; repeated failed approaches `1` → `0`), clearly labeled **simulated**. Keep live Geniffy relevance `1.0` and measured latency (`4148.84 ms` retrieval on 2026-12-17) separate and label them live.
7. **2:45–3:00 Truthful status, safety & close** — show Settings interoperability badges truthfully (`opencode`/`codex` stay `user_action_required` until ORION has a synced exchange-marker row for them; `chatgpt` stays `blocked_by_external_configuration`), mention Skills Review approval and `correct()` for stale fixes, and restate that only memories/handoffs/markers/sanitized transcripts are shared. (Separate submission item: add a screenshot/short clip of the coding agent connected to Geniffy plus a note in the README for "Built with Geniffy".)

---

## 3. Capability Verification Status (as of 2026-12-18)

### Three-agent knowledge exchange matrix (ORION ↔ OpenCode ↔ Codex)

| Direction | Status | Evidence / Gap |
|---|---|---|
| ORION -> Geniffy (write) -> fresh ORION session (read) | **Implemented and live-verified** | Live isolated space test: exchange marker, failed attempt, 7-section handoff, session save, fresh SDK client retrieval passed (`test_geniffy_live_cross_agent.py`) |
| ORION -> OpenCode | **Live-verified at the memory layer** | ORION backend SDK wrote marker `ORION-CHECK-20261217-5d2e4a` (`source:f74046e2ab5e4d7e89eb7d8885ce0349`, labels `agent_source=orion`, `memory_type=exchange.marker`) into `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481`; OpenCode `geniffy-orion` MCP search retrieved it |
| OpenCode -> Geniffy (own memory read/write) | **Implemented and live-verified** | OpenCode Geniffy tools saved and found marker `OPENCODE-XAGENT-7f3c9a` on 2026-12-17 |
| OpenCode -> ORION shared project space | **Live-verified at the memory layer** | OpenCode MCP `geniffy-orion` wrote `OPENCODE-CHECK-20261217-6c1e9b` into `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481` and ORION SDK read it back; ORION status badge still needs an ORION synced `exchange.marker` row with `agent_source=opencode` |
| ORION -> Codex | **Live-verified at the memory layer** | Fresh Codex CLI used `geniffy-orion.search` to retrieve ORION marker `ORION-CHECK-20261217-5d2e4a` from the shared project space |
| Codex -> Geniffy shared project space -> ORION | **Live-verified at the memory layer** | Codex wrote `CODEX-CHECK-20261218-b8d4e2` via `geniffy-orion.remember` with no `space` argument; Codex Desktop read it back; ORION SDK independently found it in `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481`; ORION status badge still needs an ORION synced `exchange.marker` row with `agent_source=codex` |
| OpenCode -> Codex | **Live-verified at the memory layer** | Fresh Codex CLI used `geniffy-orion.search` to retrieve OpenCode marker `OPENCODE-CHECK-20261217-6c1e9b` from the shared project space |
| Codex -> OpenCode | **Written to shared space; fresh OpenCode read not separately recorded** | `CODEX-CHECK-20261218-b8d4e2` is in the same project space OpenCode's `geniffy-orion` MCP is bound to and ORION SDK read it back; OpenCode fresh-session retrieval of this exact marker has not been separately recorded |
| ChatGPT / Claude Desktop -> Geniffy / ORION | **Blocked by Geniffy connector limitation** | Official ChatGPT plugin and Claude Desktop custom connector use browser OAuth, which reaches only the owner's own memory; tools expose no `space` argument, so they cannot target the ORION repository space. User action alone cannot fix this; requires an explicit bridge/relay or alternative (see GENIFFY_MCP_SETUP section 4) |

> **Codex evidence note:** only `CODEX-CHECK-20261218-b8d4e2` is valid Codex project-space evidence. The earlier `CODEX-CHECK-20261218-a7c3f1` was written with a stale account-level key inherited from an old process and did not land in the project space — do not cite it.
>
> ORION's `POST /api/v1/memory/exchange` can record a marker with `agent_source=opencode|codex|chatgpt` for the authorized workspace and the integration tests verify the status transitions. That is ORION-side plumbing; it is **not** claimed as independent agent authorship until the external agent actually writes its own marker through the shared space (OpenCode and Codex have both now done so via MCP). ChatGPT's attempted write `CHATGPT-CHECK-20261217-b84f3d` was independently checked on 2026-12-17 and stored only in ChatGPT's account-level own memory (`source:13f4d8bc73c8486295e96bafd13dc32c`), not in `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481`.

### Feature classification

| Capability | Classification |
|---|---|
| Geniffy SDK health, briefing, context, search, ask, correct, delete, export, forget | Implemented and live-verified (live smoke test) |
| Canonical project ID, normalized repo URL, explicit space mapping | Implemented and live-verified (unit tests + live isolated test space derived from repo ID) |
| Unified metadata labels + provenance rendering | Implemented and live-verified (live labels returned on search hits) |
| Failed-attempt retrieval, handoff retrieval, fresh-session continuation | Implemented and live-verified (isolated disposable space) |
| 7-section handoff + legacy backward compatibility | Implemented and live-verified (live handoff persisted with labels; rendered sections verified unit/integration) |
| Exchange markers + session save | Implemented and live-verified (exchange marker + `session().save()` live in isolated space) |
| Incremental `changes()` + `files` SDK wrappers | Implemented but not live-verified (contract-tested with integration fakes; not exercised against hosted Geniffy during this run) |
| Durable outbox, idempotency, retries, approval policy default | Implemented; integration-tested; live sync verified; live worker outage/retry behavior relies on worker stack |
| Settings UI identity/interoperability/provenance/handoff fields | Implemented; typechecked (`npm run typecheck`) |
| OpenCode shared project-space connection | Configured and live-verified via `geniffy-orion` MCP marker `OPENCODE-CHECK-20261217-6c1e9b` in `staging_repository_31ff31c9-4341-44d0-bd9c-22b78d020481` with a **space-limited key** (id 761, Windows User env `GENIFFY_PROJECT_MCP_KEY`); limited-key probe confirmed no-space project search works and another space is refused (`out_of_scope`) |
| Codex shared project-space connection (third agent) | Configured and live-verified: Codex CLI `0.157.1`/Desktop use `geniffy-orion` with `GENIFFY_PROJECT_MCP_KEY`; personal `geniffy@geniffy` plugin disabled in `%USERPROFILE%\.codex\config.toml`; root `AGENTS.md` requires `geniffy-orion` only. Codex wrote/read `CODEX-CHECK-20261218-b8d4e2` (no `space` arg), ORION SDK independently found it, and Codex retrieved ORION marker `ORION-CHECK-20261217-5d2e4a` and OpenCode marker `OPENCODE-CHECK-20261217-6c1e9b` via `geniffy-orion.search`; ORION Settings badge stays `user_action_required` until an ORION synced `exchange.marker` row with `agent_source=codex` exists |
| Skills Review ("Approve before agents use them") | **USER ACTION REQUIRED** — dashboard setting at `https://geniffy.com/app/skills/review`; not verifiable from repo |
| ChatGPT / Claude Desktop shared-space connection | Blocked by Geniffy connector limitation (browser OAuth reaches only the owner's own memory; no `space` argument); Claude Code CLI not installed and requires paid Claude/Anthropic billing, so Codex is the third agent. Requires an explicit bridge/relay or truthful limitation |
| Three-agent benchmark in `scripts/benchmark_geniffy_memory.py` | Script itself reports `three_agent_interop.status = not_executed` (it does not launch external sessions) while truthfully listing `separately_verified_agents: [orion, opencode, codex]`, evidence markers, and ChatGPT/Claude connector limitations; simulated/local/live categories measured |

---

## 4. Benchmark Report

The script explicitly separates categories:
- `simulated_agent_behavior` (**simulated**): deterministic provider behavior with vs without retrieved memory.
- `local_deterministic_memory` or `live_geniffy` (**local** or **live**): measured retrieval latency, relevance, isolation, duplicate suppression, handoff retrieval, failed-attempt retrieval, continuation.
- `three_agent_interop` (**three-agent**): reports truthful `not_executed` for the script itself (it does not launch external agents) while listing separately verified agents (`orion`, `opencode`, `codex`), their evidence markers, and ChatGPT/Claude Desktop connector limitations rather than fabricating metrics.
- Top-level `baseline_no_memory` / `experiment_geniffy_enabled` duplicate the simulated scenario for backward compatibility.

### Commands
```powershell
# Local deterministic (no network)
.venv\Scripts\python.exe scripts\benchmark_geniffy_memory.py

# Live Geniffy (isolated disposable space; cleaned up after run)
.venv\Scripts\python.exe scripts\benchmark_geniffy_memory.py --live
```

### Measured results — 2026-12-17

**Simulated agent behavior (same in both runs by design; wall-clock includes live latency in live mode):**

| Metric | Baseline (memory off) | Experiment (shared memory on) |
|---|---:|---:|
| Repeated failed approaches | 1 | 0 |
| Tool calls | 5 | 3 |
| Prompt tokens (local run) | 1056 | 1573 |
| Task verified | true | true |

**Live Geniffy quality measurements** (`mode: live_geniffy_api`, isolated repo `bench-f0e23101c1`, 2026-12-17):

| Metric | Measured |
|---|---:|
| Retrieval latency | 4148.84 ms |
| Sync latency (first / idempotent duplicate) | 24048.97 ms / 1445.69 ms |
| Relevance expected terms (`sslmode`, `ssl=require`, `pool_pre_ping`) | 3/3 = 1.0 |
| Isolation sentinel leaked into target space | false (passed) |
| Duplicate occurrences in retrieved context | 0 (passed) |
| Handoff retrievable in context | true |
| Failed attempt retrievable | true |
| Memories retrieved / briefing present | 8 / true |
| Three-agent interop status | `not_executed` by this script; ORION ↔ OpenCode ↔ Codex live-verified separately via markers `ORION-CHECK-20261217-5d2e4a`, `OPENCODE-CHECK-20261217-6c1e9b`, `CODEX-CHECK-20261218-b8d4e2`; ChatGPT/Claude Desktop browser-OAuth limitation documented |

**Local deterministic measurements** (same run configuration, no network): retrieval `4.79 ms`; sync `0.31 / 0.25 ms`; relevance `1.0`; isolation passed; duplicates `0`; handoff retrievable; failed attempt retrievable; memories retrieved `2`; briefing present. These local numbers validate logic only; live hosted Geniffy latency is inherently network-dependent and varied between runs.

---

## 5. Test Commands & Verification Evidence

```powershell
# Unit + integration memory suites (includes project identity, exchange endpoint,
# session save, canonical handoff, RBAC denials, outbox/retry)
.venv\Scripts\python.exe -m pytest tests/unit/test_memory_service.py tests/integration/test_memory_api_and_e2e.py -q

# Opt-in live Geniffy smoke + isolated live cross-agent verification
$env:RUN_LIVE_GENIFFY_SMOKE = "1"
.venv\Scripts\python.exe -m pytest tests/integration/test_geniffy_live_smoke.py tests/integration/test_geniffy_live_cross_agent.py -q

# Static checks
.venv\Scripts\python.exe -m ruff check services/memory/src/orion_memory services/api/src/orion_api/services/memory_store.py services/api/src/orion_api/routes/memory.py services/api/src/orion_api/routes/sessions.py scripts/benchmark_geniffy_memory.py tests/unit/test_memory_service.py tests/integration/test_memory_api_and_e2e.py tests/integration/test_geniffy_live_cross_agent.py
.venv\Scripts\python.exe -m mypy services/memory/src/orion_memory
Push-Location apps\web; npm run typecheck; Pop-Location
```

Observed on 2026-12-17:
- Unit + integration memory suites: **23 passed**.
- Live smoke test: **1 passed**; live cross-agent isolated test: **1 passed**.
- Ruff: all checks passed; Mypy: no issues in 10 source files; web `tsc --noEmit`: passed.

Observed on 2026-12-18 (Codex third-agent verification + codex interoperability support):
- Codex CLI `0.157.1` with `geniffy-orion` and personal `geniffy@geniffy` plugin disabled: `codex mcp list` showed only `geniffy-orion` enabled with `GENIFFY_PROJECT_MCP_KEY`; Codex wrote/read `CODEX-CHECK-20261218-b8d4e2`; Codex CLI retrieved `ORION-CHECK-20261217-5d2e4a` and `OPENCODE-CHECK-20261217-6c1e9b` via `geniffy-orion.search`; ORION's SDK independently found the Codex marker facts in the project space.
- `codex` added to `AgentSource`, handoff/exchange request literals, ORION interoperability reporting, and the typed web client; memory unit + integration suites **23 passed**, ruff all checks passed, mypy no issues in 10 source files, web `tsc --noEmit` passed, and the local benchmark run reports the updated three-agent category (`separately_verified_agents: [orion, opencode, codex]`).

Live cross-agent test details (`tests/integration/test_geniffy_live_cross_agent.py`): uses disposable space `staging_repository_live-xagent-<unique>` (cleaned with `forget_space` in `finally`), writes an exchange marker tagged `agent_source=opencode` (ORION-side plumbing), a failed attempt, canonical handoff and session transcript; a brand-new client/service retrieves them with provenance labels and handoff event, verifies label metadata (`agent_source`, `project_id`, `destination_agent`, `visibility_scope`), and confirms no production space was touched. Independent OpenCode and Codex tool authorship was verified separately (`OPENCODE-XAGENT-7f3c9a`, `OPENCODE-CHECK-20261217-6c1e9b`, `CODEX-CHECK-20261218-b8d4e2`).

---

## 6. User Actions Required

1. **OpenCode**: done on this machine — space-limited key (id 761) is stored in the Windows User environment as `GENIFFY_PROJECT_MCP_KEY`; restart OpenCode so its background service picks up the rotated limited key instead of the earlier account-level key. Optionally call `POST /api/v1/memory/exchange` with `agent_source=opencode` to record an ORION-side synced marker row and flip the Settings badge.
2. **Codex**: done on this machine — `%USERPROFILE%\.codex\config.toml` has `[mcp_servers.geniffy-orion]` using `GENIFFY_PROJECT_MCP_KEY`, personal `[plugins."geniffy@geniffy"]` is `enabled = false`, and root `AGENTS.md` requires `geniffy-orion` only. Restart any already-open Codex Desktop window so it reloads the disabled plugin; optionally call `POST /api/v1/memory/exchange` with `agent_source=codex` to flip the Settings badge.
3. **Skills Review (USER ACTION REQUIRED)**: in the Geniffy app open `https://geniffy.com/app/skills/review` and turn on **"Approve before agents use them"** for the shared project space/team, so a person approves a learned skill before teammates' agents follow it.
4. **ChatGPT / Claude Desktop**: official ChatGPT plugin and Claude Desktop custom connector are blocked by the browser-OAuth connector limitation (no `space` access). Choose explicitly: accept the truthful limitation, implement an ORION-managed relay via personal memory, or add an API-key bridge/action.
5. **Submission artifacts**: replace the README demo-video/slides placeholders after recording, and complete the developer feedback form before the 19 Dec 2026 deadline.

---

## 7. Known Limitations & Troubleshooting

- **No claim of universal chat sharing**: only sanitized memories/markers/handoffs/session transcripts are shared; full chat history is never claimed as shared.
- **External connector verification**: ChatGPT status stays `blocked_by_external_configuration` (Claude Desktop shares that browser-OAuth limitation), and OpenCode/Codex stay `user_action_required` in ORION's status until a synced exchange marker from that agent exists in `memory_sync_events` (even though their direct MCP writes are live-verified at the memory layer).
- **Codex config hygiene**: keep `[plugins."geniffy@geniffy"] enabled = false` and use only `geniffy-orion` for ORION work; if Codex is already open, restart it after config changes. CLI checks on a ChatGPT account should pass a supported model such as `-m gpt-5.6-luna`; `gpt-6-astra` may return `model_not_found` in the CLI only.
- **Latency variance**: first live sync can take many seconds (indexing); set `wait_for_indexing` in demos and avoid timing out HTTP clients. Outbox retries handle failures; `last_error` is visible.
- **Optional SDK surfaces**: `changes()`, `files`, `session().save()` are implemented and fake-contract tested; `session().save()` live-tested; `files`/`changes` may depend on Geniffy plan/API availability and should be verified against the live plan before demoing.
- **UI truthfulness**: if backend Geniffy is disabled/unreachable, status shows disconnected/degraded and chat responses carry the degraded memory notice rather than fabricated history.
- **Benchmark scope**: simulated provider behavior demonstrates the intended mechanics; local metrics isolate logic; live metrics measure hosted latency/quality; three-agent external verification is not fabricated — separately verified markers are cited, and the benchmark script itself still reports `not_executed` for in-script external agent sessions.
