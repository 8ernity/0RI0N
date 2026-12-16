<p align="center">
  <img src="https://www.buildathon.studio1hq.com/brand-kit/readme-banner.jpg" alt="Buildathon 2026 by Studio1" width="100%" />
</p>

<div align="center">
  <br />
  <p>
    <img src="apps/web/public/logo.png" alt="ORION Logo" height="72" />
    &nbsp;&nbsp;
    <img src="docs/assets/orion-text-logo.png" alt="ORION" height="62" />
  </p>
</div>

<h1 align="center">ORION</h1>

<p align="center">
  Autonomous AI engineering control plane with persistent shared repository memory, self-healing CI/security repair playbooks, and approval-gated Draft PRs for engineering teams.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Buildathon-2026-2f8cff?style=flat-square" alt="Buildathon 2026" />
  <img src="https://img.shields.io/badge/Problem%20statement-PS--05-f26a1b?style=flat-square" alt="Problem statement PS-05" />
  <img src="https://img.shields.io/badge/Memory-Geniffy-17b26a?style=flat-square" alt="Built with Geniffy" />
  <a href="https://orion-8ernity.onrender.com"><img src="https://img.shields.io/badge/Web%20App-orion--8ernity.onrender.com-14F5D0?style=flat-square" alt="Live Web App" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow?style=flat-square" alt="License MIT" /></a>
</p>

<p align="center">
  <a href="#demo">Demo</a> ·
  <a href="#the-problem">Problem</a> ·
  <a href="#what-we-built">What we built</a> ·
  <a href="#how-geniffy-is-used">Geniffy</a> ·
  <a href="#impact">Impact</a> ·
  <a href="#how-it-works">Architecture</a> ·
  <a href="#run-it-locally">Run it</a> ·
  <a href="#team">Team</a>
</p>

<div align="center">
  <img src="docs/assets/orion-dashboard.png" alt="ORION Engineering Workspace" width="900" />
</div>

---

> [!IMPORTANT]
> **Autonomous Execution Boundaries & Safety Commitments:**
> - **Code-Enforced Policies:** Guardrails, risk classes (`R0`–`R4`), and authorization checks are enforced in Python control-plane code—never left to probabilistic prompts.
> - **Read-Only & Draft PR Only:** ORION never pushes directly to `main`, never auto-merges, and creates Draft PRs only after test/scanner verification passes or human approval is confirmed.
> - **PostgreSQL Remains Authoritative:** Neon/PostgreSQL holds users, workspaces, RBAC, sessions, tasks, and outbox sync state; **Geniffy** powers cross-session long-term semantic memory, Skills, and Timeline state.
> - **Untrusted Memory Boundary:** Retrieved Geniffy memories and matched skills are sanitized and wrapped inside `[UNTRUSTED PAST CONTEXT]` delimiters so historical data cannot override system security rules.

---

## Demo

| | |
| --- | --- |
| Video (3 minutes) | `<add-3-minute-demo-video-link>` |
| Live app | [orion-8ernity.onrender.com](https://orion-8ernity.onrender.com) · Windows Desktop via `start-desktop.bat` |
| Slides (PDF) | `<add-slides-pdf-link>` (see [docs/BUILDATHON_DEMO.md](docs/BUILDATHON_DEMO.md)) |
| Problem statement | **PS-05 · Shared Memory for Coding Agents** ([all statements](https://www.buildathon.studio1hq.com/problem-statements)) |

---

## The problem

Autonomous coding agents and engineering assistants suffer from session amnesia: every time a developer opens a new conversation, switches AI providers (Gemini, OpenAI, Anthropic, OpenRouter, Groq, DeepSeek), moves between Web and Desktop clients, or triggers an autonomous CI/security repair worker, all hard-won context disappears. Agents end up re-scanning the same false positives, repeating failed fixes that already broke tests yesterday, losing track of open follow-ups, and burning extra tokens re-investigating codebase architecture from scratch.

---

## What we built

**ORION** (*Orchestrated Repository Intelligence & Operations Network*) is a Web + Tauri 2 Desktop engineering platform backed by FastAPI, PostgreSQL (Neon), Redis/Celery, isolated execution sandboxes, and GitHub App integration—powered by **Geniffy (`geniffy==0.8.0`)** as its persistent, team-shared engineering memory layer.

With ORION + Geniffy, developers and autonomous agents can:
1. **Collaborate across fresh sessions with zero context loss:** Start a task on any AI provider, save verified fixes, failed approaches, architectural decisions, and **Continue Fresh** structured handoffs into Geniffy, then resume seamlessly in a clean session with **Geniffy Shared Memory** provenance badges.
2. **Self-improve via a Geniffy Skills Playbook Loop:** Reproduce CI failures or scanner vulnerabilities, match proven repository repair skills (`space.skills.match`), verify candidate edits with real test/scanner checks, report `helped=True/False` (`space.skills.outcome`), and retire failing skills—turning one verified fix into repeatable team muscle memory.
3. **Track open engineering state & security triage cleanly:** Automatically surface **Due / Active Now**, **Open Intentions** (auto-closed to `"done"` when verified fixes pass), **Learned Lessons**, and **Episodes** via Geniffy Timeline & State, plus persist `[Known False Positive]` / `[Verified Security Fix]` triage decisions to silence noisy security alerts.

### Operator Surfaces

| Surface | Route / Location | Capabilities |
|---|---|---|
| **Interactive Workspace** | `/` | Multi-turn AI chat across providers, **↗ Continue Fresh** one-click Geniffy handoff divider (`Continued from ...`), file tree inspection, live diffs, and Draft PR approval cards. |
| **Security & Monitoring** | `/security` | Continuous SAST/SCA/secret/workflow scanning, scheduled daily monitoring alerts in chat, and Geniffy-backed false-positive / verified-fix triage. |
| **CI Monitor** | `/ci-monitor` | Failing GitHub Actions workflow diagnosis, sandbox reproduction, and automated Skill-assisted repair dispatches. |
| **Mission Control & PRs** | `/mission-control`, `/pull-requests` | Live worker execution telemetry, Draft PR diffs, and human approval gates. |
| **Memory & Context Settings** | `/settings` | Compact collapsible dashboard for isolated scopes (`User`, `Workspace`, `Repository`), Briefing Inspector, Semantic Ask (`sdk.ask`), **Timeline & Engineering State**, **Repair Playbook Skills** (`Helped`/`Didn't Help`/`Retire`/`Restore`), Export/Forget Space, and live Cross-Agent Demo runner. |

---

## How Geniffy is used

ORION cleanly separates concerns: **PostgreSQL** owns auth, RBAC, sessions, and transactional outbox durability, while **Geniffy** (`services/memory/src/orion_memory/`) owns semantic retrieval, Skills playbooks, Timeline state, and cross-session continuity.

| Step | What happens | Code |
| --- | --- | --- |
| **Save** | Sanitizes secrets (`ghp_`, DB URLs, private keys), classifies outcomes (`repair.verified`, `repair.failed`, `ci.failure.resolved`, `security.finding.resolved`, `session.handoff`, `finding.false_positive`), and queues a PostgreSQL transactional outbox event pushed asynchronously by Celery to Geniffy (`memories.add` + `sources.wait`). | [services/memory/src/orion_memory/](services/memory/src/orion_memory/), [services/api/src/orion_api/services/memory_store.py](services/api/src/orion_api/services/memory_store.py), [services/worker/src/orion_worker/tasks.py](services/worker/src/orion_worker/tasks.py) |
| **Return** | Users or autonomous pipelines return in a brand-new chat (`Continue Fresh` with zero copied PostgreSQL messages), switch inference providers, switch Web ↔ Desktop, or launch a background CI/finding repair worker—or another coding agent connects via Geniffy's official MCP server (`https://api.geniffy.com/mcp`). | [services/api/src/orion_api/routes/sessions.py](services/api/src/orion_api/routes/sessions.py), [docs/GENIFFY_MCP_SETUP.md](docs/GENIFFY_MCP_SETUP.md) |
| **Retrieve** | Before reasoning, ORION verifies current workspace/repo RBAC and retrieves `briefing()`, `context_full()`, `search()`, Timeline state (`now()`, `lessons()`, open `intentions()`), and matching repair playbooks (`skills.match()`), stripping prompt-injection patterns and wrapping context in untrusted delimiters. | [services/memory/src/orion_memory/client.py](services/memory/src/orion_memory/client.py), [services/memory/src/orion_memory/retrieval.py](services/memory/src/orion_memory/retrieval.py), [services/orchestrator/src/orion_orchestrator/agent_runtime.py](services/orchestrator/src/orion_orchestrator/agent_runtime.py) |
| **Continue** | Agents avoid past failed fixes, reuse verified playbook steps in [ci_repair.py](services/orchestrator/src/orion_orchestrator/workflows/ci_repair.py) and [finding_repair.py](services/orchestrator/src/orion_orchestrator/workflows/finding_repair.py), report `skills.outcome(helped=True/False)` after verification, auto-close resolved open `intentions`, and suppress triaged false positives. | [services/orchestrator/src/orion_orchestrator/engine.py](services/orchestrator/src/orion_orchestrator/engine.py), [services/api/src/orion_api/routes/memory.py](services/api/src/orion_api/routes/memory.py), [MemorySettings.tsx](apps/web/src/components/settings/pages/MemorySettings.tsx) |

- **Spaces:** Server-generated, RBAC-isolated Geniffy spaces derived strictly from internal database IDs (`<env>_user_<id>`, `<env>_workspace_<id>`, and `<env>_repository_<id>`). Client-supplied space IDs are never trusted, and revoking workspace/repo access immediately blocks retrieval.
- **Data:** Outbound payloads pass through [sanitization.py](services/memory/src/orion_memory/sanitization.py) before entering PostgreSQL or Geniffy (redacting credentials and blocking full source dumps). Every scope supports full **Export JSON**, per-item **Correct / Delete**, and explicit typed confirmation for **Forget Scope** (`sdk.forget_space`).

---

## Impact

Measured impact from the reproducible ORION + Geniffy benchmark (`uv run python scripts/benchmark_geniffy_memory.py --live` against hosted `api.geniffy.com`):

| Metric | Memory Disabled (Baseline) | Live Geniffy Memory Enabled | Improvement |
| --- | --- | --- | --- |
| **Repeated Failed Attempts** | `1` repeated failure | `0` repeated failures | Resolved on Attempt 1 |
| **Agent Tool Calls** | `5` tool calls | `3` tool calls | **-40% tool calls** |
| **Output Token Consumption** | `420` output tokens | `210` output tokens | **-50% output tokens** |
| **Live Context Retrieved** | `0` historical memories | `8` memories + `briefing()` loaded | Immediate cross-session continuity |

Beyond token & tool savings:
- **Verified Repair Feedback Loop:** Skills matched on CI failures or security findings are only rewarded (`helped=True`) when real sandbox verification passes, preventing broken advice from resurfacing.
- **Zero-Noise Security Triage & Self-Closing Intentions:** Marking a scanner finding as a false positive persists across future continuous scans, and verified repairs automatically close matching open intentions.
- **Fail-Open Reliability:** Circuit breaking (`_CircuitBreaker`) and non-blocking Celery outbox sync guarantee Geniffy outages never stall agent execution or lose PostgreSQL task state.

---

## How it works

```mermaid
flowchart TD
    UI["Web (Next.js 16) & Desktop (Tauri 2)"] <==>|HTTP / REST / SSE| API["FastAPI Control Plane & RBAC"]
    API -->|Task & Outbox Write| PG[("Neon / PostgreSQL")]
    API <==>|Authorized Retrieval & Handoffs| MEM["orion_memory Service"]
    ORCH["Orchestrator & Workflows (CI / Finding Repair)"] <==>|briefing / context / skills.match| MEM
    MEM <==>|AsyncGeniffy SDK + Sanitization| GEN[("Geniffy Cloud API")]
    PG -->|Transactional Outbox| CEL["Celery / Embedded Worker"]
    CEL -->|Sanitized Events + Outcomes| MEM
    ORCH <==>|Multi-Provider AI Gateway| LLM["Gemini / OpenRouter / OpenAI / Anthropic / Groq / DeepSeek / Ollama"]
    ORCH -->|Isolated Sandbox Execution & Draft PRs| GH["Hardened Sandbox & GitHub App"]
```

1. **Request & Authorization:** Web/Desktop clients authenticate via Supabase/GitHub OAuth + HTTP-only sessions + CSRF protection. `GENIFFY_API_KEY` stays strictly server-side.
2. **Pre-Reasoning Context Assembly:** Before an agent turn or repair workflow starts, `retrieve_authorized_context()` queries Geniffy's `briefing()`, `context_full()`, `search()`, Timeline state (`now`, `lessons`, `intentions`), and `skills.match()`, filtering injection patterns before injecting context into whichever LLM provider is active.
3. **Verification & Async Learning:** Code fixes run inside isolated sandboxes (`VerificationRunner` + `SecurityScanningEngine`). Outcomes flow transactionally to PostgreSQL and asynchronously via Celery to Geniffy (`memories.add`, `skills.outcome`, and `set_intention`).

---

## Project structure

```text
ORION/
├── README.md                                  # Project overview & Buildathon submission guide
├── .env.example                               # All backend/frontend env vars (no committed secrets)
├── .mcp.json.example                          # Official Geniffy MCP server config example
├── .gitignore                                 # Excludes .env, local SQLite DB, build artifacts
├── pyproject.toml                             # Python workspace & uv dependencies
├── start.bat / start-desktop.bat              # Windows Web & Tauri Desktop launchers
├── apps/
│   ├── web/                                   # Next.js 16 + React 19 + Tailwind CSS 4 web UI
│   │   └── src/components/settings/pages/     # Settings UI incl. collapsible MemorySettings.tsx
│   └── desktop/                               # Tauri 2 + Vite + Rust desktop app wrapping web UI
├── packages/
│   ├── contracts/                             # Shared Pydantic domain & policy contracts
│   └── policy/                                # Deterministic ToolBroker & R0–R4 security rules
├── services/
│   ├── memory/src/orion_memory/               # Dedicated Geniffy SDK adapter, sanitization, skills & timeline
│   ├── api/src/orion_api/                     # FastAPI routes (memory, sessions, security, GitHub, webhooks)
│   ├── orchestrator/src/orion_orchestrator/   # Agent runtime, CI/finding repair specialists, model gateway
│   └── worker/src/orion_worker/               # Celery / embedded background outbox sync & scanners
├── infra/migrations/versions/                 # Alembic migrations (incl. 0014_geniffy_memory, 0015_session_handoff)
├── scripts/                                   # Benchmark, migration, OpenAPI & monitoring helpers
├── tests/                                     # Unit, API integration, security & cross-session E2E suites
└── docs/                                      # Architecture, GENIFFY_INTEGRATION.md, GENIFFY_MCP_SETUP.md, BUILDATHON_DEMO.md
```

---

## Run it locally

### Prerequisites
- **Python 3.11+** and **[uv](https://github.com/astral-sh/uv)**
- **Node.js 20.9+** & **npm**
- *(Optional, for Desktop)* **Rust / Cargo** (`apps/desktop/src-tauri`)

### Quick Setup

```bash
git clone https://github.com/8ernity/0RI0N..git ORION
cd ORION
cp .env.example .env    # Add GENIFFY_API_KEY, GENIFFY_ENABLED=true, DATABASE_URL, and at least one AI provider key
uv sync --extra dev
uv run alembic upgrade head
```

**Start Backend API & Web App:**
```bash
# Terminal 1 — FastAPI control plane (http://127.0.0.1:8000)
uv run uvicorn orion_api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Next.js 16 frontend (http://localhost:3000)
cd apps/web
npm install
npm run dev
```

*(On Windows, you can also run `start.bat` for Web+API or `start-desktop.bat` for the compiled Tauri 2 Desktop app + embedded background worker.)*

### Verify & Run Benchmark

```bash
# Run Geniffy memory, Skills, Timeline, CI repair, repository source, and security suites
uv run pytest tests/unit/test_memory_service.py tests/integration/test_memory_api_and_e2e.py tests/integration/test_workflow_ci_repair.py tests/integration/test_security_monitoring.py tests/integration/test_session_repository_source.py tests/integration/test_chat_security_draft_pr.py -v

# Opt-in live Geniffy API smoke test (uses a dedicated disposable space)
RUN_LIVE_GENIFFY_SMOKE=1 GENIFFY_API_KEY=<key> uv run pytest tests/integration/test_geniffy_live_smoke.py -v

# Reproduce memory-off vs memory-on benchmark
uv run python scripts/benchmark_geniffy_memory.py --live
```

Never commit `.env`. Keep `GENIFFY_API_KEY` exclusively on the backend (`services/api` and `services/worker`), never in frontend bundles or Tauri client code.

---

## Tech stack

| Layer | Choice |
| --- | --- |
| **Frontend** | Next.js `16.4.5`, React `19.2.x`, TypeScript, Tailwind CSS 4 |
| **Desktop** | Tauri 2 (`orion-desktop`), Vite 6, WebView2, Native OS Notifications & System Tray |
| **Backend** | FastAPI `0.115+`, Python `3.11+`, SQLAlchemy (Async) + Alembic, Celery + Redis |
| **Database** | Neon PostgreSQL (authoritative operational store & transactional outbox; SQLite for offline tests) |
| **AI model** | Multi-provider Gateway: Google Gemini, OpenRouter, OpenAI, Anthropic, Groq, DeepSeek, Cohere, Cloudflare Workers AI, Ollama |
| **Memory** | **Geniffy** (`geniffy==0.8.0` `AsyncGeniffy` SDK + official MCP `https://api.geniffy.com/mcp`) |

---

## Pre-Existing Project Disclosure

- **Built Before Buildathon 2026:** The core ORION platform (FastAPI backend, Next.js + Tauri 2 workspace & settings console, GitHub App OAuth/webhooks, Neon/PostgreSQL models, transactional outbox, Celery worker, multi-provider AI gateway, isolated sandboxes, and continuous security monitoring).
- **Built / Upgraded During Buildathon 2026:** Full Geniffy integration (`services/memory/src/orion_memory`), migrations `0014_geniffy_memory` & `0015_session_handoff_and_finding_triage`, strict credential sanitization & prompt-injection containment, server-isolated user/workspace/repository spaces, **Continue Fresh** 1-click chat handoffs (`Continued from <chat>` divider), **Geniffy Skills Playbook Loop** (`skills.match` / `outcome` / `retire` / `restore`) inside CI & finding repair, **Geniffy Timeline & State** (`now`, `episodes`, `lessons`, `intentions` auto-closing on verified fixes), Geniffy-backed security false-positive triage, collapsible **Memory & Context** dashboard UI, live cross-agent continuity demo, opt-in live Geniffy smoke tests, and reproducible benchmark.
- **Additional Documentation:** [docs/GENIFFY_INTEGRATION.md](docs/GENIFFY_INTEGRATION.md), [docs/GENIFFY_MCP_SETUP.md](docs/GENIFFY_MCP_SETUP.md), [docs/BUILDATHON_DEMO.md](docs/BUILDATHON_DEMO.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SECURITY.md](docs/SECURITY.md).

---

## Team

| Name | Role | GitHub |
| --- | --- | --- |
| **Arpan Biswas** | Creator, Principal Architect & Full-Stack Engineer | [@8ernity](https://github.com/8ernity) |

---

## Submission checklist

- [x] **Save, return, retrieve & continue:** Verified across unit, integration, and live hosted `api.geniffy.com` spaces (including Continue Fresh handoffs, Skills Playbook Loop, and Timeline State)
- [x] **Geniffy wired into the core flow:** Linked above across [orion_memory](services/memory/src/orion_memory/), [sessions.py](services/api/src/orion_api/routes/sessions.py), [memory.py](services/api/src/orion_api/routes/memory.py), [ci_repair.py](services/orchestrator/src/orion_orchestrator/workflows/ci_repair.py), [finding_repair.py](services/orchestrator/src/orion_orchestrator/workflows/finding_repair.py), and [engine.py](services/orchestrator/src/orion_orchestrator/engine.py)
- [ ] **3-minute demo video & slides PDF:** Replace `<add-3-minute-demo-video-link>` and `<add-slides-pdf-link>` once final video/slides are exported
- [x] **Secret safety:** `.env.example` committed, `.gitignore` excludes `.env`, and `GENIFFY_API_KEY` stays strictly server-side
- [ ] **Developer feedback form:** Final submission step before judging lock

---

<p align="center">Built at <a href="https://www.buildathon.studio1hq.com">Buildathon 2026</a> by Studio1 · Memory by <a href="https://geniffy.com">Geniffy</a></p>
