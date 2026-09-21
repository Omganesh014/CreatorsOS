import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, generate_latest
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app import auth as auth_mod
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
    if get_settings().auth_mode == "dev":
        import logging

        logging.getLogger(__name__).warning(
            "AUTH_MODE=dev: login-free development mode active — every caller "
            "is the admin dev user. Set AUTH_MODE=oauth for production."
        )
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
app.include_router(auth_mod.router)

# Rendered artifacts (narration, stills, clips, final MP4) live under
# MEDIA_DIR; render-stage agents write <media_dir>/runs/<run_id>/<agent>.
_media_root = Path(settings.media_dir)
_media_root.mkdir(parents=True, exist_ok=True)


# Secure serving (default): requires a valid browser session cookie, an API
# key header, or a short-lived signed ?t= token — <img>/<video> tags cannot
# send headers, hence the token. Set MEDIA_PROTECTED=false for plain static
# serving (dev convenience). Path traversal is blocked by resolving the final
# path and asserting it stays under the media root.
@app.get("/media/{file_path:path}", include_in_schema=False)
def serve_media(
    file_path: str,
    t: str | None = None,
    principal: auth_mod.Principal = Depends(auth_mod.get_principal),
) -> FileResponse:
    current = get_settings()
    if current.media_protected:
        authorized = principal.is_authenticated or auth_mod.verify_media_token(t)
        if not authorized:
            raise HTTPException(status_code=401, detail="not authorized for media")
    candidate = (_media_root / file_path).resolve()
    if not candidate.is_relative_to(_media_root.resolve()):
        raise HTTPException(status_code=404, detail="not found")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(candidate)


@app.get("/health", tags=["health"])
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/metrics", tags=["health"])
def metrics(request: Request) -> Response:
    """Prometheus exposition, gated by METRICS_TOKEN when configured."""
    expected = get_settings().metrics_token
    if expected:
        header = request.headers.get("authorization", "")
        provided = header.removeprefix("Bearer ").strip() or request.query_params.get("token", "")
        if not hmac.compare_digest(provided, expected):
            raise HTTPException(status_code=401, detail="metrics token required")
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
