"""Browser authentication: Google OIDC sign-in + DB-backed cookie sessions.

Design:
  * No passwords. Identity comes from an OAuth/OIDC provider (Google); the
    backend exchanges the authorization code server-side so provider tokens
    never touch the browser.
  * Sessions are opaque random tokens stored hashed (SHA-256) in the
    ``user_sessions`` table; the cookie holds only the raw token and is
    HttpOnly + SameSite=Lax (+ Secure when COOKIE_SECURE is set).
  * Every authenticated caller resolves to a ``Principal``: either a browser
    user (session cookie) or an operator (``X-API-Key``, ADR-0002). Both are
    accepted everywhere; ownership rules apply to user principals.
"""

import hashlib
import hmac
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session as DBSessionType
from starlette.requests import HTTPConnection

from app.config import get_settings
from app.db import get_db
from app.models import User, UserSession
from app.schemas import MediaTokenOut, UserOut
from app.security import ApiKey, resolve_api_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

GOOGLE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_ENDPOINT = "https://openidconnect.googleapis.com/v1/userinfo"

STATE_COOKIE = "creatoros_oauth_state"
# 10 minutes is plenty for a human to complete the redirect round-trip.
STATE_TTL_S = 600


@dataclass
class Principal:
    """The resolved caller identity: browser user or operator API key."""

    user: User | None = None
    session: UserSession | None = None
    api_key: ApiKey | None = None

    @property
    def is_authenticated(self) -> bool:
        return self.user is not None or self.api_key is not None

    @property
    def is_admin(self) -> bool:
        return bool(self.user and self.user.is_admin)

    @property
    def user_id(self) -> str | None:
        return self.user.id if self.user else None


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Sessions
# --------------------------------------------------------------------------


def create_session(db: DBSessionType, user: User) -> tuple[UserSession, str]:
    """Mint a session row + raw cookie token (stored only in the cookie)."""
    settings = get_settings()
    raw = f"cosess_{secrets.token_urlsafe(32)}"
    row = UserSession(
        token_hash=_hash_token(raw),
        user_id=user.id,
        expires_at=datetime.now(UTC) + timedelta(seconds=settings.session_ttl_s),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, raw


def set_session_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_s,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(key=settings.session_cookie_name, path="/")
# --------------------------------------------------------------------------
# Principal resolution (the single dependency every endpoint uses)
# --------------------------------------------------------------------------


def enforce_auth() -> bool:
    """Auth is enforced once any credential mechanism is configured.

    Dev mode never rejects: callers are auto-authenticated as the dev user,
    so ownership/authorization code paths stay exercised without a login.
    """
    if is_dev_mode():
        return False
    settings = get_settings()
    return settings.require_api_key or settings.oauth_enabled


def is_dev_mode() -> bool:
    """True when AUTH_MODE=dev (login-free development)."""
    return get_settings().auth_mode == "dev"


DEV_USER_EMAIL = "dev@creatoros.local"
_dev_user_id: str | None = None


def _get_dev_user(db: DBSessionType) -> User:
    """Deterministic development identity: admin, stable across restarts.

    Injected by ``get_principal`` in AUTH_MODE=dev so requests flow through
    the *real* principal → ownership → authorization code instead of
    bypassing it.
    """
    global _dev_user_id
    if _dev_user_id:
        cached = db.get(User, _dev_user_id)
        if cached is not None:
            return cached
    user = db.query(User).filter(User.email == DEV_USER_EMAIL).first()
    if user is None:
        user = User(
            provider="dev",
            subject="dev-user",
            email=DEV_USER_EMAIL,
            name="Dev User",
            is_admin=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    elif not user.is_admin:
        user.is_admin = True
        db.commit()
    _dev_user_id = user.id
    return user


def get_principal(request: HTTPConnection, db: DBSessionType = Depends(get_db)) -> Principal:
    """Resolve the caller's identity.

    AUTH_MODE=dev injects the deterministic dev user for every request —
    no cookie or key needed, but projects still get an ``owner_id`` and
    scoping still runs. Otherwise: session cookie first, then API key.
    """
    if is_dev_mode():
        return Principal(user=_get_dev_user(db))
    found = resolve_session_user(request, db)
    if found is not None:
        user, session = found
        return Principal(user=user, session=session)
    api_key_row = resolve_api_key(request, db)
    if api_key_row is not None:
        api_key_row.last_used_at = datetime.now(UTC)
        db.commit()
        return Principal(api_key=api_key_row)
    return Principal()


def require_principal(principal: Principal = Depends(get_principal)) -> Principal:
    """Guard for endpoints that must never be anonymous when auth is on."""
    if enforce_auth() and not principal.is_authenticated:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    return principal


def require_user(principal: Principal = Depends(require_principal)) -> Principal:
    """Guard for endpoints that need a browser user (not just an API key)."""
    if principal.user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="browser sign-in required"
        )
    return principal


def scope_project_query(query: Any, principal: Principal) -> Any:
    """Restrict a Project query to what this principal may see.

    Admins and operator API keys see everything; regular users see only the
    projects they own. Unauthenticated callers see nothing.
    """
    if principal.is_admin or (principal.api_key is not None and principal.user is None):
        return query
    if not principal.is_authenticated:
        from sqlalchemy import sql

        return query.filter(sql.false())
    from app.models import Project

    return query.filter(Project.owner_id == principal.user_id)


def can_view_project(project: Any, principal: Principal) -> bool:
    if principal.is_admin or (principal.api_key is not None and principal.user is None):
        return True
    if not principal.is_authenticated:
        return False
    return project.owner_id == principal.user_id


# --------------------------------------------------------------------------
# Signed media tokens (<img>/<video> tags can't send headers)
# --------------------------------------------------------------------------


def media_token_now() -> tuple[str, int]:
    """(token, expiry_epoch) valid for MEDIA_TOKEN_TTL_S from now.

    The token authorizes *media reads* for its TTL — equivalent to holding a
    session cookie for /media, but usable inside <img src=...> attributes.
    """
    settings = get_settings()
    exp = int(time.time()) + settings.media_token_ttl_s
    sig = hmac.new(
        settings.auth_secret.encode(), f"media:{exp}".encode(), hashlib.sha256
    ).hexdigest()
    return f"{exp}.{sig}", exp


def verify_media_token(token: str | None) -> bool:
    if not token:
        return False
    settings = get_settings()
    try:
        exp_str, sig = token.split(".", 1)
        exp = int(exp_str)
    except ValueError:
        return False
    now = int(time.time())
    if exp < now - settings.media_token_ttl_s:  # one window of clock-skew grace
        return False
    expected = hmac.new(
        settings.auth_secret.encode(), f"media:{exp}".encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(sig, expected)




def resolve_session_user(
    request: HTTPConnection, db: DBSessionType
) -> tuple[User, UserSession] | None:
    """Look up the caller's session from the cookie; None if absent/invalid."""
    settings = get_settings()
    raw = request.cookies.get(settings.session_cookie_name)
    if not raw:
        return None
    row = (
        db.query(UserSession)
        .filter(
            UserSession.token_hash == _hash_token(raw),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
        .first()
    )
    if row is None:
        return None
    return row.user, row

# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------


@router.get("/mode")
def auth_mode_status() -> dict[str, object]:
    """Public snapshot of the active auth mode (lets the UI skip login UI)."""
    settings = get_settings()
    return {"mode": settings.auth_mode, "oauth_enabled": settings.oauth_enabled}


@router.get("/login")
def login(next_url: str | None = None) -> RedirectResponse:
    """Kick off the Google OIDC authorization-code flow with CSRF state."""
    settings = get_settings()
    if is_dev_mode():
        # No OAuth in dev: bounce straight to the app as the dev user.
        frontend = settings.cors_origins[0].rstrip("/") if settings.cors_origins else ""
        target = next_url if next_url and next_url.startswith("/") else "/"
        return RedirectResponse(f"{frontend}{target}" if frontend else target)
    if not settings.oauth_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OAuth is not configured - set GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET",
        )

    redirect_uri = settings.oauth_redirect_url or "http://localhost:8000/auth/callback"
    state = secrets.token_urlsafe(24)
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    response = RedirectResponse(f"{GOOGLE_AUTH_ENDPOINT}?{urlencode(params)}")
    # HttpOnly keeps JS away from it; SameSite=Lax survives the external
    # top-level GET navigation back to /auth/callback.
    response.set_cookie(
        key=STATE_COOKIE,
        value=f"{state}|{next_url or ''}",
        max_age=STATE_TTL_S,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return response


@router.get("/callback")
def callback(
    request: Request,
    db: DBSessionType = Depends(get_db),
    code: str | None = None,
    state: str | None = None,
) -> Response:
    """Exchange the code server-side, upsert the user, mint the session."""
    settings = get_settings()
    if not settings.oauth_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="oauth disabled"
        )

    expected = request.cookies.get(STATE_COOKIE, "")
    expected_state, _, next_url = expected.partition("|")
    if (
        not code
        or not state
        or not expected_state
        or not hmac.compare_digest(state, expected_state)
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid OAuth state")

    redirect_uri = (
        settings.oauth_redirect_url or str(request.base_url).rstrip("/") + "/auth/callback"
    )
    try:
        token_res = httpx.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
            timeout=15,
        )
        token_res.raise_for_status()
        access_token = token_res.json()["access_token"]
        userinfo_res = httpx.get(
            GOOGLE_USERINFO_ENDPOINT,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        userinfo_res.raise_for_status()
        claims: dict[str, Any] = userinfo_res.json()
    except Exception:  # noqa: BLE001 - clean error page, never a stack trace
        logger.exception("oauth callback failed")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="provider sign-in failed"
        ) from None

    subject = str(claims.get("sub", ""))
    email = str(claims.get("email", "")).lower()
    if not subject or not email:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="incomplete provider profile"
        )

    user = db.query(User).filter(User.provider == "google", User.subject == subject).first()
    if user is None:
        user = db.query(User).filter(User.email == email).first()
    first_user = db.query(User.id).first() is None
    if user is None:
        user = User(provider="google", subject=subject, email=email)
        db.add(user)
    user.name = claims.get("name") or user.name
    user.avatar_url = claims.get("picture") or user.avatar_url
    # Admin: explicit allowlist wins; otherwise the very first account bootstraps.
    user.is_admin = settings.is_admin_email(email) or bool(user.is_admin) or first_user
    user.last_login_at = datetime.now(UTC)
    db.commit()
    db.refresh(user)

    _, raw_token = create_session(db, user)

    # Land the browser on the frontend app (CORS_ORIGINS[0] is the trusted UI).
    target = next_url if next_url.startswith("/") else "/"
    frontend = settings.cors_origins[0].rstrip("/") if settings.cors_origins else ""
    response: Response = RedirectResponse(f"{frontend}{target}" if frontend else target)
    set_session_cookie(response, raw_token)
    response.delete_cookie(key=STATE_COOKIE, path="/")
    return response


@router.get("/me", response_model=UserOut)
def me(principal: Principal = Depends(require_user)) -> User:
    """The signed-in browser user (401 when anonymous, 403 for API keys)."""
    return principal.user  # type: ignore[return-value]


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: DBSessionType = Depends(get_db),
) -> dict:
    """Revoke the session row and clear the cookie (idempotent)."""
    found = resolve_session_user(request, db)
    if found is not None:
        _, session_row = found
        session_row.revoked_at = datetime.now(UTC)
        db.commit()
    clear_session_cookie(response)
    return {"status": "ok"}


@router.get("/media-token", response_model=MediaTokenOut)
def issue_media_token(principal: Principal = Depends(require_principal)) -> MediaTokenOut:
    """Short-lived signed token for <img>/<video> tags (headers impossible)."""
    from datetime import datetime as _dt

    token, exp = media_token_now()
    return MediaTokenOut(token=token, expires_at=_dt.fromtimestamp(exp, tz=UTC))

