# Shared contracts

Machine-readable JSON Schemas that both sides of the platform agree on:

| File | Purpose |
| --- | --- |
| `project-config.schema.json` | The 6 questions the user answers when creating a project (niche, length, style, audience, language, upload time). Validated by the frontend form and the backend `POST /projects` endpoint. |
| `agent-io.schema.json` | The input/output contract per agent in the 10-agent pipeline. The orchestrator validates each agent's output against this before passing it downstream. |
| `run-events.schema.json` | Events streamed from backend to frontend over SSE while a run executes. Drives the React Flow pipeline visualization. |

## Validation

- **Frontend**: schemas can be imported at build time (e.g. via `ajv`) to power form validation.
- **Backend**: Pydantic models are generated/kept in sync manually today; the schemas are the source of truth for field names and enums. A future improvement is generating Pydantic models from these schemas.

## Pipeline order

The orchestrator runs agents strictly in order, and each agent's input is the
accumulated context of the project config plus all previous agents' outputs:

```
trend → planner → research → competitor → script → seo → voice → video → thumbnail → quality → upload
```

## Prompt & artifact versioning

Each `AgentResult` records `contract_version`, `prompt_version`, and `model`
so any output change can be traced to the exact prompt lineage (migration
`0005`). Research emits *verified claims* (evidence pipeline: query plan →
search → dedup → source-quality scoring → claim extraction → cross-source
verification) and quality is a multi-dimension production gate
(approve / revise / regenerate thresholds at 85 / 70).
