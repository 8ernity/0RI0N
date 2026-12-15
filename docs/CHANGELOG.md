# Documentation Changelog

## Unreleased

- Chat accepts pictures: attach with +, paste, or drag and drop (up to 4 per message, PNG/JPEG/WebP/GIF). Pictures are shrunk and re-encoded in the browser, checked by their real file type on the server, stored in a new `message_attachments` table, and sent to vision-capable models (Gemini, Claude, GPT-4o and others). If the chosen model cannot read images, ORION uses a vision-capable fallback or says so.

## v0.5 — 2026-12-09 — Background app, CI-verified fixes, Changes panel

- Added the Windows background app (`uv run orion background install`): tray icon, starts at login, scheduler and workers run inside the API process (no Docker or Redis). See `BACKGROUND_MODE.md`.
- Added `ORION_REPAIR_VERIFICATION=github_actions`: ORION re-scans a fix itself, opens a draft PR whose body states the tests were not run, then comments the repository's GitHub Actions result on the PR. Added periodic GitHub App permission refresh for installs that cannot receive webhooks.
- Chat now lists what ORION did as readable steps ("Read 3 files", "Edited 2 files", "Ran 2 commands") built from the recorded tool calls, with exit codes and durations.
- Added `GET /api/v1/sessions/{id}/changes` (per-file patches with +/- counts) and a **Show git diff** side panel in chat that shows one file at a time.
- Policy form gained an explicit "Allow ORION to run the workflows" switch; repairs are refused while the saved policy is disabled.

## v0.4 — 2026-11-13 — Secure autonomous CI-repair hardening

- Added server-side `AuthSession`/`OAuthState` records: signed session tokens carry `sid`, sessions are revocable, OAuth state is single-use, and callback responses no longer return tokens in JSON.
- Bound CSRF to the server-side session with a legacy raw-token fallback; removed the dev-login token from response bodies.
- Completed GitHub App lifecycle: installation bind/sync, suspension/deletion/uninstallation handling, short-lived installation tokens, and private-repository authorization.
- Rewrote the transactional outbox with claim/ack semantics, broker-acknowledged dispatch, exponential backoff, stuck-event reaping, and idempotent at-least-once processing.
- Hardened delivery: changed files and deletions derive only from the sandbox's staged diff; writes require active installation, revalidated permissions, explicit repo consent, non-protected target branch, and non-empty passing checks. Duplicate PR prevention remains enforced.
- Removed fake fixes/verification from CI repair, issue-to-PR, and dependency-update workflows; unreproducible or unverifiable work now ends `BLOCKED`.
- Persisted verification evidence on `runs.checks_json`/`runs.result_json`; Mission Control, workspace verification, `/repositories`, and `/ci-monitor` render only real backend data.
- Added migrations `0003_auth_and_automation_completion` and `0004_run_verification_evidence`; head is `0004_run_evidence`.
- Verification: 159 pytest tests, ruff, mypy (74 files), frontend typecheck and production build all pass. Details in `AUTONOMOUS_CI_REPAIR.md`.

## v0.2 — 2026-11-10 — ORION reference-informed expansion

- Branded the documentation as **ORION — Orchestrated Repository Intelligence & Operations Network**; preserved original system's trusted execution, isolation, checkpointing and audit invariants.
- Added a sourced reference alignment against wshm and ShipIT Forge, explicitly distinguishing behavior inspiration from code reuse.
- Expanded requirements for issue classification, duplicate detection, PR health/staleness, readiness ranking, conflict detection, incremental syncing, secure command parsing, skills/routines, scanner-first review, whole-repo audit, release/history/help outputs, provider usage/fallback, notifications, context export, backup and compensation.
- Added multi-forge interfaces as **P2**, without claiming GitHub/GitLab/Gitea/Azure DevOps parity in initial release.
- Documented strict `no auto-merge/no auto-approve` in V1 and source-provenance requirements for security findings.
- Added API schema, persistence, workflows, security controls, UI routes, fixtures, rollout phases, operations runbooks and source citations for all expanded capabilities.
- Added proposed `SKILLS_ROUTINES.md`, `CLI_TUI.md` and revised model/provider configuration; all remain specification, not shipping code.

## v0.1 — 2026-11-10 — Initial ASEP specification

- Created original implementation documentation: four autonomous flagship workflows, LangGraph-based orchestration, policy-enforced tools, ephemeral sandbox, verification evidence, GitHub App and dashboard.
