# CreatorOS frontend

Next.js 16 (App Router) + TypeScript + Tailwind v4 + shadcn/ui + React Flow
dashboard for the CreatorOS pipeline: create a project, press **Generate**,
and watch the 14-agent pipeline light up on a live board (WebSocket → SSE →
polling fallbacks), then read every agent's output rendered as content — plus
the rendered video, captions, and thumbnail from the media-artifacts stage.

## Development

```bash
npm install
npm run dev
```

Open http://localhost:3000. The backend must run on `http://localhost:8000`
(default `NEXT_PUBLIC_API_URL`, override via env). See `../docs/SETUP.md`.

## Scripts

| Script | Purpose |
| --- | --- |
| `npm run dev` | Dev server |
| `npm run build` / `npm run start` | Production build / serve |
| `npm run lint` | ESLint |
| `npm test` | Vitest + Testing Library (script generator, agent result views) |

## Key areas

- `app/` — pages (dashboard, new-project form, project view, settings/API keys).
- `components/` — `pipeline-board.tsx` (live React Flow board),
  `agent-results.tsx` (per-agent readable renderers; raw JSON behind a toggle),
  `project-view.tsx` (generate/rerun/retry/cancel + results + media playback).
- `lib/` — typed API client (`api.ts`), agent metadata (`pipeline.ts`),
  TypeScript mirrors of the backend contracts (`types.ts`), script Markdown
  export (`script.ts`).
