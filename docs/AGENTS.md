# Agent contracts

Each agent is a small, focused module with a typed contract: `(config, context) -> output`.
The orchestrator validates every output before passing it downstream.

## Pipeline order

```
trend → planner → research → competitor → script → seo → voice → video → thumbnail → quality → upload
```

The machine-readable versions live in [`shared/agent-io.schema.json`](../shared/agent-io.schema.json).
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
| `thumbnail` | script + seo | `{"title_text": str, "style": str, "colors": [str], "composition": str}` |
| `quality` | everything | `{"dimensions": [{"name": str, "score": int}], "score": int (0..100), "decision": "approve"\|"revise"\|"regenerate", "issues": [str], "fixes": [str], "approved": bool}` — production gate: score ≥ 85 approve, 70–84 revise, < 70 regenerate; only `approve` yields `approved: true`, anything else blocks upload |
| `upload` | script + seo + video + quality | `{"title": str, "description": str, "scheduled_time": str, "visibility": str, "video_url": str\|null}` |

## Notes

- **Mock mode**: every agent returns deterministic sample output matching the
  output schema (no network calls). This is how the skeleton demo works.
- **Real mode** (`GEMINI_API_KEY` set): agents call Gemini with a prompt that
  embeds the contract and asks for a JSON object matching the output schema.
- **Validation**: outputs are validated against Pydantic models in
  `backend/app/pipeline/base.py`; a mismatch raises `AgentContractError`.

## Tools (per agent, future)

| Agent | Planned tools |
| --- | --- |
| trend | YouTube trending search (V2) |
| research | Web search API (V2), source citation |
| competitor | YouTube search API (V2) |
| script | Gemini long-context drafting |
| seo | Keyword tooling (V2) |
| voice | ElevenLabs TTS (V3) |
| video | Pexels stock footage + FFmpeg/MoviePy (V3) |
| thumbnail | Image generation / compositing (V3) |
| quality | LLM self-review + checklist (V2) |
| upload | YouTube Data API v3 OAuth2 (V3) |
