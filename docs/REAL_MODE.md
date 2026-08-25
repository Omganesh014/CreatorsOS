# Real mode — real script, real voice, real video, real YouTube upload

This guide turns CreatorOS from its deterministic **mock** demo into a pipeline
that produces a real MP4 from a real Gemini-written script and real narration,
optionally fronted by an AI talking-head presenter, and publishes it straight to
YouTube.

Everything degrades gracefully: a missing key never crashes a run, it just
falls back to the next-best provider (and the run's `manifest.json` records
exactly what actually ran). Read [the honesty gate](#the-quality-gate-decides-whether-you-upload)
section — it explains why a free-only run may refuse to upload, by design.

---

## TL;DR — the quickest path to a real, uploadable video

```bash
cp .env.example .env
# edit .env:
GEMINI_API_KEY=...          # real script/research/SEO/quality  (required for real mode)
PEXELS_API_KEY=...          # real stock footage (free key)      -> satisfies the visual gate
# (edge-tts narration is free and needs no key)

docker compose up -d postgres redis
docker compose up -d --build backend worker    # the worker runs the pipeline
cd frontend && npm install && npm run dev       # http://localhost:3000
```

Create a project → **Generate** → watch the board. When it completes, open the
run's manifest (`mode: "premium"`) and play the MP4. To also publish to YouTube,
do the [YouTube setup](#step-4--direct-youtube-upload) and set
`YOUTUBE_UPLOAD_ENABLED=true`.

---

## What "real" means

Real mode is a single switch: **set `GEMINI_API_KEY` and the pipeline runs for
real.** With the key absent (and `MOCK_MODE` unset) every LLM stage returns
deterministic sample output instead. You can also force the mode explicitly with
`MOCK_MODE=true|false`, which overrides the key-based default.

The 14 agents split into two groups:

| Group | Agents | Mock mode | Real mode |
| --- | --- | --- | --- |
| **LLM stages** | trend, planner, research, competitor, script, seo, voice, quality | deterministic sample text | real Gemini calls |
| **Render stages** | tts, footage, render, thumbnail | *always run for real* | *always run for real* |
| **Publish** | upload | prepares a draft (never publishes) | publishes **iff** enabled + approved |

The important consequence: **even mock mode renders a real, playable MP4** — it
just narrates a canned script over placeholder visuals. Real mode is what makes
the *script, research, SEO and the quality judgment* real, and unlocks the paid
voice/footage/avatar providers.

---

## Provider matrix

| Capability | Provider | Key | Cost | Fallback if absent |
| --- | --- | --- | --- | --- |
| Script / research / SEO / quality | Google Gemini | `GEMINI_API_KEY` | paid (has free tier) | mock mode |
| Narration (voice) | ElevenLabs | `ELEVENLABS_API_KEY` | paid | → edge-tts |
| Narration (voice) | Microsoft Edge neural TTS | *(none)* | **free** | → synthetic beeps |
| Scene footage | Pexels | `PEXELS_API_KEY` | **free** | → generated gradient stills |
| Talking-head presenter | D-ID | `D_ID_API_KEY` | paid | → Pexels/stills |
| Talking-head presenter | HeyGen | `HEYGEN_API_KEY` | paid | → Pexels/stills |
| Publish | YouTube Data API v3 | OAuth (see below) | free | prepared draft |

The TTS chain is **ElevenLabs → edge-tts → synthetic**, and footage is
**avatar → Pexels → generated stills**. `manifest.json` reports `mode: "premium"`
when any paid provider was used, else `mode: "free"`, plus the exact provider per
stage.

---

## The quality gate decides whether you upload

This is the one non-obvious thing worth understanding before you wonder why a
run "failed at upload".

The `quality` agent scores eleven dimensions 0–100 and returns a decision:

- **≥ 85** → `approve` (`approved: true`)
- **70–84** → `revise` (`approved: false`)
- **< 70** → `regenerate` (`approved: false`)

The orchestrator's content-policy gate **blocks upload unless `approved` is
true** — it deliberately fails the run at the `upload` stage otherwise. Quality
is a real production gate, not a rubber stamp.

On top of the score, real mode applies an **honesty rule**: if narration
degraded to *synthetic beeps*, or if *all* footage was *generated stills*, the
affected dimension is capped at 40 and the decision is forced to `revise`
(`approved: false`). So a run with no real voice **and** no real footage will not
upload — by design.

**What this means in practice — to get an upload you need all of:**

1. `GEMINI_API_KEY` set (real mode), and Gemini scores the package **≥ 85**;
2. narration that isn't synthetic — **edge-tts (free) is enough**, or ElevenLabs;
3. footage that isn't all-generated — **Pexels (free) is enough**, or the avatar;
4. `YOUTUBE_UPLOAD_ENABLED=true` with valid credentials.

If Gemini scores the content 70–84, the run stops at `upload` with
`blocked: quality approval required`. That's the gate working. Improve the brief,
or tune `QUALITY_APPROVE_THRESHOLD` / `QUALITY_REVISE_THRESHOLD` in `.env` if you
want a looser bar.

---

## Step 1 — a minimal real video (Gemini + edge-tts + Pexels)

```bash
GEMINI_API_KEY=your-gemini-key      # https://aistudio.google.com/apikey
PEXELS_API_KEY=your-pexels-key      # https://www.pexels.com/api/ (free)
# edge-tts narration is free and automatic — no key needed
```

This alone produces a real, uploadable video: Gemini writes and judges it,
edge-tts narrates it, Pexels supplies footage, FFmpeg renders it with burned-in
captions. `mode` will be `premium` (Gemini + Pexels are paid-tier providers in
the manifest's accounting).

## Step 2 — nicer narration (ElevenLabs)

```bash
ELEVENLABS_API_KEY=your-key
ELEVENLABS_VOICE_ID=21m00Tcm4TlvDq8ikWAM   # or any voice id from your account
```

When present, ElevenLabs takes priority over edge-tts.

## Step 3 — talking-head avatar (optional)

Replaces the per-scene stock/still footage with a single AI presenter clip
lip-synced to the narration. Any failure (no key, no face, provider error,
timeout) falls back to the Pexels/stills path automatically.

**D-ID (recommended — uses *your* real narration audio):**

```bash
AVATAR_ENABLED=true
AVATAR_PROVIDER=d-id
D_ID_API_KEY=your-d-id-key          # dashboard key, or raw "email:password"
# a presenter face — either is enough:
AVATAR_IMAGE_URL=https://.../face.jpg     # public image URL, or
AVATAR_IMAGE_PATH=/app/media/face.png     # local image file
```

D-ID uploads your ElevenLabs/edge-tts narration and the face, so the presenter
speaks in the exact voice the rest of the pipeline uses.

**HeyGen (alternative — uses HeyGen's own voice):**

```bash
AVATAR_ENABLED=true
AVATAR_PROVIDER=heygen
HEYGEN_API_KEY=your-key
HEYGEN_AVATAR_ID=...
HEYGEN_VOICE_ID=...
```

HeyGen cannot consume our local audio track, so it renders from the script text
using its own TTS voice. Because the avatar clip's source is `"avatar"` (not
`"generated"`), it satisfies the visual side of the quality gate.

## Step 4 — direct YouTube upload

The upload uses an OAuth2 **installed-app refresh token** — no browser at run
time. One-time setup:

1. In the [Google Cloud Console](https://console.cloud.google.com/): create a
   project, **enable "YouTube Data API v3"**, and configure the OAuth consent
   screen (External is fine; add yourself as a **Test user** while unverified).
2. Create an **OAuth client ID of type "Desktop app"**. Note its client id/secret.
3. Mint a refresh token with the bundled helper (pure standard library):

   ```bash
   cd backend
   python scripts/get_youtube_refresh_token.py \
       --client-id <id> --client-secret <secret>
   ```

   It opens Google's consent screen, captures the code on `127.0.0.1:8765`, and
   prints the three `.env` lines.
4. Paste them into `.env` and enable uploads:

   ```bash
   YOUTUBE_UPLOAD_ENABLED=true
   YOUTUBE_CLIENT_ID=...
   YOUTUBE_CLIENT_SECRET=...
   YOUTUBE_REFRESH_TOKEN=...
   YOUTUBE_PRIVACY_STATUS=private     # private | unlisted | public
   YOUTUBE_CATEGORY_ID=22             # 22 People & Blogs, 27 Education, 28 Sci&Tech
   YOUTUBE_MADE_FOR_KIDS=false
   ```

New uploads default to **private** so you can review before making them public.
The custom thumbnail is set best-effort (unverified channels can't set one; the
upload still succeeds).

---

## Running it

Real render + upload work happens in the **worker** (the ARQ consumer), so the
worker must be running. The `backend` and `worker` containers share the `media`
volume, so artifacts the worker writes are served by the backend at `/media/...`.

**Docker (canonical):**

```bash
docker compose up -d postgres redis
docker compose up -d --build backend worker
# optional metrics/dashboards:
docker compose --profile ops up -d prometheus grafana
```

**Local (alternative):** run Postgres/Redis in compose, then two processes from
`backend/` (needs Python 3.12 and **FFmpeg on PATH**):

```bash
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000     # API
python -m worker                               # pipeline worker (separate shell)
```

---

## Smoke test — prove each layer is real

1. **Health:** `curl http://localhost:8000/health` → ok.
2. **Generate:** create a project in the UI and click **Generate** (or
   `POST /projects/{id}/runs`). Watch the board light up stage by stage.
3. **Inspect the manifest** — the honest bill of materials:

   ```bash
   curl http://localhost:8000/runs/<run_id>/manifest
   ```

   Verify: `mode: "premium"`; `providers.llm` is a Gemini model (not `mock`);
   `providers.tts` is `elevenlabs` or `edge-tts` (not `synthetic`);
   `providers.footage` is `pexels` or `avatar` (not `generated`); and
   `degradation` is empty.
4. **Play the video:** open `video.video_url` from the manifest
   (`http://localhost:8000/media/runs/<run_id>/...mp4`). Confirm real narration,
   footage/avatar, and burned-in captions.
5. **YouTube:** when enabled and approved, `manifest.youtube.status` is
   `uploaded` with a watch `url` and `video_id`; the upload agent's output also
   carries a `studio_url`. Open the video in YouTube Studio to confirm.

A quick "is it real end-to-end" checklist lives in the manifest alone — if
`mode` is `free`/`mock` or any provider is `synthetic`/`generated`/`mock`, that
layer fell back.

---

## Cost, safety & known limitations

- **Per-run LLM budget.** `COST_BUDGET_USD` (default `1.0`) hard-stops a run
  before it spends more on Gemini tokens. Raise it for longer scripts.
- **Timeouts & circuit breaker.** Each stage is bounded by `AGENT_TIMEOUT_S`
  (default 240s — bump it if avatar/upload need longer); a run that fails
  `CIRCUIT_BREAKER_THRESHOLD` (default 3) times stops retrying.
- **Privacy first.** Uploads are `private` by default; nothing publishes unless
  `YOUTUBE_UPLOAD_ENABLED=true` *and* the quality gate approves.
- **Upload retries are idempotent.** CreatorOS records a content-addressed,
  durable publish claim before calling YouTube and returns the stored video on
  retry. Interrupted uploads resume their stored session. If that session has
  expired, CreatorOS fails closed rather than risk a duplicate; inspect Studio
  before manual recovery. See [upload idempotency](UPLOAD_IDEMPOTENCY.md).
- **Avatar cost/latency.** D-ID/HeyGen render asynchronously; `AVATAR_POLL_TIMEOUT_S`
  (default 300s) caps how long we wait before falling back.

---

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| Board runs but `mode: "mock"` | `GEMINI_API_KEY` empty (or `MOCK_MODE=true`). Set the key. |
| Run **fails at `upload`** with `quality approval required` | Quality scored < 85 or the honesty rule fired. Improve the brief, add real voice/footage, or lower `QUALITY_APPROVE_THRESHOLD`. |
| `providers.tts: "synthetic"` | edge-tts couldn't run (no network for the `edge_tts` CLI) and no ElevenLabs key. |
| `providers.footage: "generated"` | No `PEXELS_API_KEY` and avatar off/failed. |
| Avatar silently ignored | `AVATAR_ENABLED` false, no presenter face, provider error, or timed out — check worker logs; it falls back on purpose. |
| Upload stays `prepared` in real mode | `YOUTUBE_UPLOAD_ENABLED` false or credentials incomplete — see worker logs. |
| `token refresh failed (400)` | Refresh token revoked/expired. Re-run `get_youtube_refresh_token.py`. |
| Video renders but 404 at `/media/...` | `backend` and `worker` must share the `media` volume (they do in compose); locally, both processes need the same `MEDIA_DIR`. |
| Worker idle, nothing runs | Is the `worker` container up? `docker compose ps`. It consumes the Redis queue. |
