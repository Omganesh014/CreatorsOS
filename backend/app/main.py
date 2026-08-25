from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, generate_latest
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api import api_keys, config, projects, runs, stream, system
from app.config import get_settings
from app.db import Base, get_engine, get_sessionmaker
from app.metrics import RATE_LIMIT_REJECTIONS
from app.observability import RequestContextMiddleware, setup_logging, setup_sentry
from app.otel import instrument_fastapi, setup_otel
from app.ratelimit import limiter
from app.security import create_bootstrap_key

setup_logging()
setup_otel()
setup_sentry()
__version__ = get_settings().app_version


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    Base.metadata.create_all(bind=get_engine())
    db = get_sessionmaker()()
    try:
        create_bootstrap_key(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="CreatorOS",
    description="AI-powered multi-agent pipeline for YouTube content.",
    version=__version__,
    lifespan=lifespan,
)

settings = get_settings()
instrument_fastapi(app)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.state.limiter = limiter
app.state.limiter.enabled = settings.rate_limit_enabled


async def _rate_limit_handler(request: Request, exc: RateLimitExceeded) -> Response:
    RATE_LIMIT_REJECTIONS.labels(scope=request.url.path).inc()
    return _rate_limit_exceeded_handler(request, exc)


app.add_exception_handler(RateLimitExceeded, _rate_limit_handler)

app.include_router(projects.router)
app.include_router(runs.router)
app.include_router(stream.router)
app.include_router(api_keys.router)
app.include_router(system.router)
app.include_router(config.router)

# Rendered artifacts (narration, stills, clips, final MP4) are served from
# MEDIA_DIR; render-stage agents write under <media_dir>/runs/<run_id>/<agent>.
_media_root = Path(settings.media_dir)
_media_root.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=_media_root), name="media")


@app.get("/health", tags=["health"])
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/metrics", tags=["health"])
def metrics() -> Response:
    """Prometheus exposition (open, like /health; scrape target for Grafana)."""
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
