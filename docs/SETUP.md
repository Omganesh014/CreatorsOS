# Setup guide

## Prerequisites

- Docker + Docker Compose
- Node.js ≥ 20 (npm)
- Python 3.12 (only if running the backend outside Docker)

## 1. Environment

```bash
cp .env.example .env
```

Everything is optional — the skeleton runs in **mock mode** without any keys.
To switch agents to real Gemini calls, add:

```bash
GEMINI_API_KEY=your-key          # https://aistudio.google.com/apikey
```

## 2. Backend (Docker, recommended)

```bash
docker compose up -d postgres redis
docker compose build backend
docker compose up -d backend
```

Backend serves on `http://localhost:8000`. API docs: `http://localhost:8000/docs`.

Check it's healthy:

```bash
curl http://localhost:8000/health
```

Rebuild after backend changes:

```bash
docker compose up -d --build backend
```

### Running the backend locally (alternative)

```bash
cd backend
python -m venv .venv && source .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

Uses the compose Postgres/Redis (`DATABASE_URL`, `REDIS_URL` in `.env`).

## 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 → create a project → **Generate** → the 14-agent
pipeline runs (mocked, instant) on the React Flow board.

To produce **real** videos (real Gemini script, real narration, real footage or
an AI talking-head presenter) and publish straight to YouTube, follow
[REAL_MODE.md](REAL_MODE.md).

## 4. Tests & lint

```bash
# backend (inside backend/)
ruff check .
pytest -q

# frontend
npm run lint
npm run build
```

## Common issues

| Symptom | Fix |
| --- | --- |
| `POST /projects` hangs / 500 | Is `postgres` up? `docker compose ps` |
| SSE board never lights up | Is `redis` up? The stream relays over Redis pub/sub |
| Backend logs "Gemini 503" | Out of quota; run in mock mode (unset `GEMINI_API_KEY`) |
| Frontend can't reach API | Check `NEXT_PUBLIC_API_URL` in `.env`, restart `npm run dev` |
