# Evaluation

Offline evaluation harness for CreatorOS agents — the "AI engineering" layer
that turns prompt tweaks into measurable deltas instead of vibes.

## What it measures

For each topic in `dataset.jsonl` the pipeline runs end-to-end and scores:

| Area | Metric |
| --- | --- |
| Research | claim count, **verified-claim ratio** (cross-source), evidence item count, **mean evidence quality** |
| Quality | the gate's own score + decision (approve/revise/regenerate) |
| Pipeline | completed vs. blocked; failed agents listed |
| Aggregate | mean quality score, mean verified ratio, prompt versions at run time |

Because every artifact records `prompt_version` (migration `0005`), you can
bump a prompt, re-run, and compare:

```
Prompt v1.0 -> mean quality 72%
Prompt v2.0 -> mean quality 81%
```

## Usage

```bash
cd backend
.venv/Scripts/python -m eval.evaluate            # mock mode (deterministic, no keys)
.venv/Scripts/python -m eval.evaluate --real     # live Gemini + tools (needs .env keys)
.venv/Scripts/python -m eval.evaluate --limit 3  # subset
.venv/Scripts/python -m eval.evaluate --json eval/report.json
```

## Adding topics

Append a line to `dataset.jsonl`: `{id, niche, length_minutes, style,
audience, expects}`. `expects` is a checklist a human reviewer can score the
research output against (factuality, source quality, citation correctness,
coverage). Automated LLM-judge scoring of `expects` is a next step.