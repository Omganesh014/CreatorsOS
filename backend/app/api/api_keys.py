"""API key management (ADR-0002).

Creation follows the bootstrap rule: while the table is empty any client may
create the first key; afterwards a valid key is required for all management.
The raw key is returned exactly once (creation only) — the stored value is a
SHA-256 hash.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import ApiKey
from app.ratelimit import limiter
from app.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyOut
from app.security import generate_api_key, key_prefix, require_key_manager

router = APIRouter(prefix="/api-keys", tags=["api-keys"])


@router.post("", response_model=ApiKeyCreated, status_code=201)
@limiter.limit(lambda: get_settings().rate_limit_key_create)
def create_api_key(
    request: Request,
    payload: ApiKeyCreate,
    db: Session = Depends(get_db),
    _manager: dict = Depends(require_key_manager),
) -> ApiKeyCreated:
    raw_key, key_hash = generate_api_key()
    row = ApiKey(name=payload.name, key_hash=key_hash, prefix=key_prefix(raw_key))
    db.add(row)
    db.commit()
    db.refresh(row)
    return ApiKeyCreated(**ApiKeyOut.model_validate(row).model_dump(), raw_key=raw_key)


@router.get("", response_model=list[ApiKeyOut])
def list_api_keys(
    db: Session = Depends(get_db),
    _manager: dict = Depends(require_key_manager),
) -> list[ApiKey]:
    return db.query(ApiKey).order_by(ApiKey.created_at.asc()).all()


@router.delete("/{key_id}", status_code=204)
def revoke_api_key(
    key_id: str,
    db: Session = Depends(get_db),
    _manager: dict = Depends(require_key_manager),
) -> None:
    row = db.get(ApiKey, key_id)
    if row is None:
        raise HTTPException(status_code=404, detail="api key not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        db.commit()
