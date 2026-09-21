"""API-key security: hashing, generation, and the FastAPI dependency.

Follows ADR-0002: raw keys start with a configurable prefix and are stored
as SHA-256 hashes; the raw value is shown only once at creation time.
"""

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Literal

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from app.config import get_settings
from app.db import get_db
from app.models import ApiKey

AuthIdentity = Literal["api_key", "bootstrap"]


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_api_key() -> tuple[str, str]:
    """Create (raw_key, key_hash). The raw key is shown exactly once."""
    prefix = get_settings().api_key_prefix
    secret = secrets.token_urlsafe(32)
    raw_key = f"{prefix}{secret}"
    return raw_key, hash_api_key(raw_key)


def key_prefix(raw_key: str) -> str:
    """Short, non-secret identifier for display (prefix + first 10 chars)."""
    settings = get_settings()
    body = raw_key[len(settings.api_key_prefix) :]
    return f"{settings.api_key_prefix}{body[:10]}"


def resolve_api_key(request: HTTPConnection, db: Session) -> ApiKey | None:
    """Non-raising lookup of the caller's API key (None if absent/invalid)."""
    settings = get_settings()
    raw_key = request.headers.get("X-API-Key") or request.query_params.get("api_key")
    if not raw_key or not raw_key.startswith(settings.api_key_prefix):
        return None
    return (
        db.query(ApiKey)
        .filter(
            ApiKey.key_hash == hash_api_key(raw_key),
            ApiKey.revoked_at.is_(None),
        )
        .first()
    )


def get_request_api_key(request: Request, db: Session = Depends(get_db)) -> ApiKey | None:
    """Resolve the caller's API key from the `X-API-Key` header.

    Returns None when authentication is disabled via config; otherwise raises
    401/403 for missing, malformed, unknown, or revoked keys.
    """
    settings = get_settings()
    if not settings.require_api_key:
        return None

    raw_key = request.headers.get("X-API-Key")
    if not raw_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="missing X-API-Key")
    if not raw_key.startswith(settings.api_key_prefix):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid API key")

    row = resolve_api_key(request, db)
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid API key")

    row.last_used_at = datetime.now(UTC)
    db.commit()
    return row


def require_api_key(
    request: Request,
    db: Session = Depends(get_db),
) -> ApiKey | None:
    """Guard for mutating endpoints. When auth is enabled, a valid key is mandatory."""
    return get_request_api_key(request, db)


def require_key_manager(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Guard for API-key management endpoints.

    Allows bootstrap: creating the very first key when the table is empty
    (no credentials exist yet). Once at least one key exists, a valid key is
    required just like any other mutating endpoint.
    """
    if db.query(ApiKey.id).first() is None:
        return {"identity": "bootstrap", "key": None}
    row = require_api_key(request, db)
    return {"identity": "api_key", "key": row}


def create_bootstrap_key(db: Session) -> ApiKey | None:
    """Create the configured bootstrap key if one is set and none exists."""
    settings = get_settings()
    if not settings.bootstrap_api_key or db.query(ApiKey.id).first() is not None:
        return None
    row = ApiKey(
        name="bootstrap",
        key_hash=hash_api_key(settings.bootstrap_api_key),
        prefix=key_prefix(settings.bootstrap_api_key),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
