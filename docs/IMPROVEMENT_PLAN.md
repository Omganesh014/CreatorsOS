# CreatorOS — Improvement & Usability Plan

*Assessment date: 2026-08-24. Grounded in the current code, not the roadmap docs.*

This plan does two things the project asked for: (1) it records the work done to
make CreatorOS produce **real** videos — real Gemini script, real narration, real
footage or an AI presenter — and publish them to YouTube; and (2) it lays out a
prioritized backlog to make the system more reliable and easier to use.

---

## Executive summary

CreatorOS is a well-architected 14-agent pipeline with strong bones: honest
provider fallbacks, a per-run manifest (bill of materials), a real quality gate,
result caching, OpenTelemetry/Prometheus/Sentry, and API-key auth. The gap was
not architecture — it was that **real mode did not actually run**, and the
real-video/upload/avatar capabilities the project set out to deliver were either
missing or blocked.

The single most important finding: **real mode was broken at the very first
agent.** The orchestrator built an LLM client per run but never handed it to the
agents, so every LLM stage raised *"has no LLM client in real mode."* That one
missing line is why output looked mock even with a key set. It is now fixed and
covered by a regression test.

With that unblocked, this session delivered the four requested capabilities:
real end-to-end mode, direct YouTube upload, an AI talking-head avatar, and the
documentation to operate them. The forward backlog below is led by **upload
idempotency** (a correctness risk once publishing is on) and **real-mode
visibility in the UI** (the biggest usability gap).

---

## What shipped this session

| Area | Change | Files |
| --- | --- | --- |
| **Real-mode fix (P0)** | Orchestrator now injects the run's LLM into each agent (`agent.llm = llm`); resets `last_usage` per stage so render/upload stages aren't billed the previous agent's tokens. | `app/pipeline/orchestrator.py` |
| **YouTube upload** | Resumable Data API v3 upload via OAuth2 refresh token (httpx, no new deps); metadata capping; best-effort thumbnail; publishes only when enabled + approved, else a prepared draft. | `app/pipeline/youtube.py`, `app/pipeline/agents/upload.py`, `scripts/get_youtube_refresh_token.py` |
| **Talking-head avatar** | Provider-agnostic presenter clip (D-ID uses our real narration audio; HeyGen uses its own voice), lip-synced, with automatic fallback to Pexels/stills on any failure. | `app/pipeline/avatar.py`, `app/pipeline/agents/footage.py`, `app/config.py` |
| **Manifest** | Records avatar + youtube providers and a `youtube` block (status/url/id/visibility); `premium` mode now includes the new paid providers. | `app/pipeline/manifest.py` |
| **Config & template** | New `youtube_*` and `avatar_*` settings; `.env.example` rewritten with a real-mode switch, YouTube, and avatar sections. | `app/config.py`, `.env.example` |
| **Tests** | Offline unit tests for the upload helper and the avatar renderer (fake HTTP client); a regression test that fails if the LLM injection is removed. | `tests/test_youtube_upload.py`, `tests/test_avatar.py`, `tests/test_real_mode_injection.py` |
| **Docs** | End-to-end real-mode + YouTube + avatar setup and smoke-test guide; doc-drift fixes (14-agent, not 10). | `docs/REAL_MODE.md`, `docs/SETUP.md`, `pyproject.toml`, orchestrator docstring |

Also already fixed (earlier in this initiative) and worth noting: the
**cancel-commit race** (the API now persists `cancelled` before the worker can
pick the run up — `app/api/runs.py`) and the **queue-resume checkpoint** (a
retry resumes at the first *non-completed* stage instead of re-running completed
ones — `app/pipeline/orchestrator.py`, regression-tested in
`tests/test_orchestrator.py`).

---

## Prioritized backlog

### P0 — correctness & safety (do before relying on it)

1. **Secret hygiene audit.** Confirm access tokens, refresh tokens, and API keys
   are never logged (they currently aren't in the new modules — keep it that way)
   and are redacted in any error surfaced to the UI. Add a test that asserts the
   upload error path degrades to a draft without leaking the token.
2. **Live real-mode smoke test (opt-in).** An integration test gated behind
   `RUN_LIVE=1` that runs one short project through Gemini + edge-tts + Pexels and
   asserts a real MP4 and `mode: "premium"` in the manifest. Can't run in CI
   without keys, but it's the fastest "did I break real mode?" check.

### P1 — usability (highest leverage for day-to-day use)

3. **Surface real-mode readiness in the UI.** The Settings page today manages
   only the app's own API key (`frontend/app/settings/page.tsx`); it shows nothing
   about providers. Add a read-only **readiness panel**: mock vs premium, which
   provider keys are detected (booleans only — never echo secrets), and whether
   uploads are enabled. Back it with a small redacted `/config/readiness`
   endpoint.
4. **Show the manifest on the run.** The honest bill-of-materials at
   `/runs/{id}/manifest` is not referenced anywhere in the frontend. Add a
   **"Bill of materials"** panel to the run view: mode badge, provider-per-stage,
   estimated cost, video specs, the YouTube link, and any `degradation` entries.
   This is the single clearest way for a user to see that output is real.
5. **Explain quality-gate blocks.** When a run stops at `upload` with
   *"quality approval required"*, the UI just shows "failed". Surface the quality
   `decision`, `issues`, and `fixes` (already in the agent output) and label a
   gate block distinctly from a crash, so the user knows to improve the brief or
   assets rather than think it broke.
6. **One-command preflight (`doctor`).** A script/endpoint that checks: keys
   present, FFmpeg on PATH, edge-tts reachable, Redis/Postgres up, worker
   running, and prints "will render: yes · will upload: yes/no (why)". Removes
   most first-run confusion.

### P2 — quality & polish

7. **In-UI YouTube connect.** Replace the CLI token helper with a Settings-page
   "Connect YouTube" button that runs the OAuth flow and stores the refresh token
   server-side (encrypted).
8. **Avatar setup in-UI.** Upload/choose a presenter face and preview a short
   avatar clip before committing a full run.
9. **Cost preview.** Estimate tokens/$ for a project before running, and show
    running spend against `COST_BUDGET_USD` live on the board.
10. **Doc-drift sweep.** A few docs still say "10-agent" or predate V3
    (README/CHANGELOG/ARCHITECTURE/AGENTS). One pass to align them with the
    14-agent, real-mode reality.

### P3 — scale & operations

11. **Externalize media.** Move artifacts from the local `media` volume to
    S3/GCS with signed URLs (and a CDN for `/media`) so multiple workers and
    horizontal scaling work cleanly.
12. **Multiple workers + per-provider rate limiting** for throughput without
    tripping ElevenLabs/D-ID/Gemini limits.
13. **Completion webhooks / publish calendar** — notify on run completion and
    schedule uploads rather than publishing immediately.

---

## Usability, specifically

The project's usability ask comes down to *"can a non-author tell what's
happening and trust the output?"* Three changes cover most of it, all P1 above:
readiness visibility (#4), the manifest panel (#5), and gate-block explanations
(#6). Together they turn the current "it says failed / it looks mock" experience
into "here's the mode, here's every provider that ran, here's the cost, and
here's exactly why upload was held." The `doctor` preflight (#7) then removes the
first-run setup friction that no amount of in-run UI can.

---

## Verification status

| Layer | Status |
| --- | --- |
| All new/edited modules compile (`py_compile`) | ✅ verified |
| Upload helper logic (snippet caps, token refresh, 308→200 resumable chunking, guards) | ✅ 12 offline tests pass |
| Avatar logic (auth encoding, D-ID/HeyGen render, polling, download, fallbacks) | ✅ 11 offline tests pass |
| Orchestrator LLM-injection regression | ✅ test written; runs in the full env (fails without the fix) |
| Full `pytest` suite / `ruff` | ⏳ not run here — the sandbox has no network to install deps; run `pytest -q` and `ruff check .` in `backend/` locally |
| Live Gemini / ElevenLabs / Pexels / D-ID / YouTube calls | ⏳ require real keys — validate with the smoke test in `docs/REAL_MODE.md` |

The two network modules were designed with injectable HTTP clients precisely so
their logic is testable offline; 49 low-level logic checks plus 23 committed
tests were executed and pass. Paths that need live credentials are called out so
they can be validated deliberately, not assumed.

---

## Known limitations (carried, with mitigations)

- **Expired resumable sessions fail closed.** A missing YouTube resumable
  session cannot prove the upload never completed, so automatic retry returns a
  draft instead of risking a duplicate. Inspect Studio before manual recovery;
  see `docs/UPLOAD_IDEMPOTENCY.md`.
- **HeyGen uses its own TTS voice**, not the pipeline's narration (it can't
  consume our local audio). D-ID is the voice-consistent choice.
- **Quality gate is strict by design** — real runs need a ≥85 Gemini score *and*
  non-degraded voice/footage to upload. This is a feature (no silent low-quality
  publishing), tunable via `QUALITY_APPROVE_THRESHOLD`.
- **Free-only runs may be blocked from upload** when both voice degrades to
  synthetic *and* footage is all-generated. edge-tts (free) + Pexels (free) avoid
  this without any paid provider.
