# Agent contracts

Each agent is a small, focused module with a typed contract: `(config, context) -> output`.
The orchestrator validates every output before passing it downstream.

## Pipeline order

```
trend → planner → research → competitor → script → seo → voice → video → tts → footage → render → thumbnail → quality → upload
```

The machine-readable version lives in [`shared/agent-io.schema.json`](../shared/agent-io.schema.json).
Below is the human-readable contract per agent.

| Agent | Input (besides project config) | Output |
| --- | --- | --- |
| `trend` | — | `{"trends": [{"title": str, "reason": str}], "angle": str, "score": int}` |
| `planner` | trend output | `{"focus": str, "queries": [{"query": str, "rationale": str, "source": "web"\|"youtube", "priority": int}]}` — decides *what* to search for before any search runs |
| `research` | trend + planner | `{"facts": [{"claim": str, "source": str}], "claims": [VerifiedClaim], "summary": str}` — `VerifiedClaim = {"claim", "evidence": [{"source", "url", "published_at", "excerpt", "quality"}], "confidence", "verified", "reasons"}`; only cross-source-verified claims reach downstream (≥ 2 independent domains or one high-trust source, recomputed in Python). Iterative: up to `RESEARCH_MAX_ROUNDS` rounds with planner queries + gap follow-ups |
| `competitor` | trend + research | `{"videos": [{"title": str, "channel": str, "strengths": [str], "weaknesses": [str]}], "differentiator": str}` |
| `script` | trend + research + competitor | `{"title": str, "sections": [{"heading": str, "body": str}], "hook": str, "cta": str}` |
| `seo` | script | `{"title": str, "description": str, "tags": [str], "keywords": [str], "category": str}` |
| `voice` | script | `{"lines": [{"text": str, "speaker": str, "tone": str}], "narrator_style": str}` |
| `video` | script + voice | `{"scenes": [{"description": str, "duration_s": int, "visuals": [str]}], "total_duration_s": int}` |
| `tts` | voice | `{"audio_url": str, "source": "elevenlabs"\|"edge-tts"\|"synthetic", "durations_s": [float], "provider": str}` — renders narration audio for every line via the TTS chain (ElevenLabs → edge-tts → synthetic tone, key-gated) |
| `footage` | video | `{"clips": [{"url": str, "source": "pexels"\|"generated", "duration_s": int}], "total_duration_s": int}` — downloads Pexels stock footage or generates gradient stills |
| `render` | voice + tts + footage + video | `{"video_url": str, "width": int, "height": int, "fps": int, "duration_s": float, "captions": bool, "captions_url": str}` — FFmpeg assembly with burned-in captions |
| `thumbnail` | script + seo + render | `{"title_text": str, "style": str, "colors": [str], "composition": str, "image_url": str, "source": "video-frame"\|"gradient"\|"concept", "frame_time_s": float\|null, "quadrant": str\|null}` — samples frames from the rendered video, scores them, and composites the title into the emptiest quadrant |
| `quality` | everything | `{"dimensions": [{"name": str, "score": int}], "score": int (0..100), "decision": "approve"\|"revise"\|"regenerate", "issues": [str], "fixes": [str], "approved": bool, "degradation": [str]}` — production gate: score ≥ 85 approve, 70–84 revise, < 70 regenerate; only `approve` yields `approved: true`, anything else blocks upload |
| `upload` | script + seo + render + thumbnail | `{"title": str, "description": str, "scheduled_time": str, "visibility": str, "status": "prepared"\|"uploaded", "video_url": str\|null, "video_id": str\|null, "studio_url": str\|null}` — real uploads use a durable, content-addressed idempotency record; retrying the same final MP4 returns the existing video rather than uploading again |

## Notes

- **Mock mode**: every agent returns deterministic sample output matching the
  output schema (no network calls). This is how the skeleton demo works.
- **Real mode** (`GEMINI_API_KEY` set): agents call Gemini with a prompt that
  embeds the contract and asks for a JSON object matching the output schema.
- **Render-stage agents** (`tts`, `footage`, `render`, `thumbnail`): these do
  not call the LLM. They synthesize or fetch media, cut it to length, and
  assemble a final MP4 with burned-in captions. Everything degrades
  gracefully: no `ELEVENLABS_API_KEY` → synthetic tone narration; no
  `PEXELS_API_KEY` → generated scene stills; no ffmpeg → the render agent
  fails with a clear message.
- **Validation**: outputs are validated against Pydantic models in
  `backend/app/pipeline/base.py`; a mismatch raises `AgentContractError`.

## Tools (per agent)

| Agent | Tool(s) used |
| --- | --- |
| trend | YouTube trending search (YouTube Data API v3) |
| planner | — (LLM) |
| research | Web search (Tavily / SerpApi) + YouTube search, source citation, cross-source verification |
| competitor | YouTube search (YouTube Data API v3) |
| script | LLM (Gemini) |
| seo | LLM (Gemini) |
| voice | LLM (Gemini) |
| video | LLM (Gemini) |
| tts | ElevenLabs → edge-tts → synthetic tone (key-gated chain) |
| footage | Pexels video search / download (or generated stills) |
| render | FFmpeg + ffprobe (assembly, captions, frame extraction) |
| thumbnail | FFmpeg frame sampling + Pillow compositing |
| quality | LLM (Gemini) |
| upload | (V3: YouTube Data API v3 OAuth2 upload, draft-first) |
