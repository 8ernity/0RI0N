# ORION Buildathon Demo & Benchmark Guide (PS-05)

This guide covers:
1. Running the **Cross-Agent Continuity Demo** (Agent A -> Geniffy Project Space -> Fresh Agent B with zero conversation history reuse).
2. Running the **Opt-In Live Geniffy Smoke Test**.
3. Reproducing the **Memory Disabled vs Enabled Benchmark**.

---

## 1. Prerequisites for Live Geniffy Demonstration

Configure backend environment variables locally (never commit keys):

```env
GENIFFY_ENABLED=true
GENIFFY_API_KEY=<YOUR_BACKEND_GENIFFY_API_KEY>
GENIFFY_ENVIRONMENT=staging
GENIFFY_REQUEST_TIMEOUT_SECONDS=15
GENIFFY_MAX_RETRIES=5
```

1. Verify `GET /api/v1/memory/status` reports `connected: true`.
2. Verify **Geniffy Review** status in your Geniffy dashboard space settings.

---

## 2. Live Cross-Agent Continuity Flow

### Via ORION UI (`Settings -> Memory & Context`)

1. Open **Settings -> Memory & Context** and select an enrolled GitHub repository.
2. Confirm status shows **CONNECTED** (no fallback or mocked states).
3. Click **Run Live Cross-Agent Demo** under **Session Handoff & Cross-Agent Continuity** (or perform two real chat sessions):
   - **Agent A** records a confirmed failed repair (`REPAIR_FAILED`), a verified resolution (`REPAIR_VERIFIED`), and a structured 7-section `SESSION_HANDOFF` (`DONE / NEXT / BROKEN / FAILED APPROACHES / VERIFIED KNOWLEDGE / REPOSITORY STATE / EVIDENCE`), waiting for Geniffy indexing (`sources.wait`).
   - **Agent B** opens a completely new session (`conversation_history_reused: false`) and retrieves the repository briefing, failed approach, verified resolution, and handoff **exclusively through Geniffy**.
4. Inspect assistant chat messages to verify the **Geniffy Shared Memory (`Source: Geniffy`)** badge distinguishing retrieved semantic memories from Postgres chat history.

### Via API (`POST /api/v1/memory/demo/cross-agent`)

Authenticated maintainers/admins can run the same two-agent workflow directly against Geniffy:

```bash
curl -X POST http://localhost:8000/api/v1/memory/demo/cross-agent \
  -H "Authorization: Bearer <YOUR_ORION_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"repo_id": "<REPO_UUID>", "wait_for_indexing": true}'
```

If `GENIFFY_ENABLED=false` or the Geniffy API cannot be reached, the endpoint fails cleanly with HTTP `503` instead of fabricating continuity.

---

## 3. Running the Opt-In Live Geniffy Smoke Test

Never runs in default offline CI; creates a temporary isolated space and cleans it up in `finally`:

```powershell
$env:RUN_LIVE_GENIFFY_SMOKE = "1"
$env:GENIFFY_API_KEY = "<YOUR_STAGING_OR_TEST_KEY>"
uv run pytest tests/integration/test_geniffy_live_smoke.py -v
```

Tests end-to-end: `.me()` health check -> `.memories.add()` -> `.sources.wait()` -> `.briefing()` -> `.search()` -> `.memories.get()` (`fetch`) -> `.memories.correct()` -> `.memories.delete()` -> `.forget_space()` cleanup.

---

## 4. Reproducible Memory-On vs Memory-Off Benchmark

Run the local deterministic benchmark:

```bash
uv run python scripts/benchmark_geniffy_memory.py
```

Or run against a live Geniffy key (`--live` creates and cleans up a temporary space):

```bash
GENIFFY_API_KEY=<YOUR_KEY> uv run python scripts/benchmark_geniffy_memory.py --live
```

### Measured Live Geniffy API & Deterministic Run Outputs (Observed)

Executed against real hosted Geniffy (`uv run python scripts/benchmark_geniffy_memory.py --live`, `repo_id: bench-7f130f8133`):

| Metric | Baseline (Memory Disabled) | Experiment (Live Geniffy Memory Enabled) | Observation |
|---|---:|---:|---|
| Repeated Failed Approaches | `1` | `0` | Eliminated wasted failing attempt |
| Tool Calls Executed | `5` | `3` | `-2` calls (`-40%`) |
| Memories & Briefing Retrieved | `0` (`briefing: false`) | `8` (`briefing: true`) | Live Geniffy `briefing()` + `search()` + `context_full()` |
| Prompt Input / Output Tokens | `636` / `420` | `1354` / `210` | `-50%` generated output tokens |
| Elapsed Wall Time (`duration_ms`) | `588.66 ms` | `3141.72 ms` | Includes live hosted `api.geniffy.com` roundtrips (local fake run: `2728.34 ms` -> `965.10 ms`) |
| Task Completion & Verification | `true` / `true` | `true` / `true` | Passed verification on attempt 1 |
