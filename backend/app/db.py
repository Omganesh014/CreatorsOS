from collections.abc import Iterator
from threading import Lock

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings

_engine: Engine | None = None
_lock = Lock()


class Base(DeclarativeBase):
    pass


def _build_engine(url: str) -> Engine:
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    poolclass = StaticPool if url == "sqlite:///:memory:" else None
    return create_engine(
        url,
        connect_args=connect_args,
        poolclass=poolclass,
        pool_pre_ping=not url.startswith("sqlite"),
    )


def get_engine() -> Engine:
    """Return the app engine, rebuilt if `DATABASE_URL` changed (used in tests)."""
    global _engine
    url = get_settings().database_url
    with _lock:
        if _engine is None or str(_engine.url) != url:
            _engine = _build_engine(url)
        return _engine


def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)


def get_db() -> Iterator[Session]:
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()
