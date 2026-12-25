import os
from collections.abc import Generator
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# ==============================================================================
# Environment & Database Engine Setup
# ==============================================================================
# Load the project-root `.env` explicitly so database config resolves reliably
# regardless of the current working directory (Uvicorn, scripts, or pytest).
_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=_ENV_PATH, override=False)

DATABASE_URL = (os.getenv("DATABASE_URL") or "").strip()
if not DATABASE_URL:
    raise RuntimeError(f"DATABASE_URL is missing or empty. Check {_ENV_PATH}")

# Shared SQLAlchemy engine (e.g., Supabase PostgreSQL pooler).
# - `pool_pre_ping=True`: tests connections before checkout to avoid stale-socket errors.
# - `pool_size` / `max_overflow`: tune down if running multiple workers/instances
#   so you don't exhaust Postgres/pooler connection limits. Supabase's pooler
#   allows 15 in total on its smallest size.
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
)

# ==============================================================================
# Session Factory & Request Dependency
# ==============================================================================
# Session factory configured for explicit transaction management in services/routes:
# - `autoflush=False`: avoids surprise flushes mid-query.
# - `autocommit=False`: requires explicit commit/rollback.
# - `expire_on_commit=False`: keeps ORM attributes readable after commit (useful
#   when returning model fields or building responses after `db.commit()`).
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a scoped SQLAlchemy session per request.

    What it does:
        Opens a `SessionLocal` instance, yields it to the route/dependency
        chain, and guarantees `db.close()` runs in `finally` even on errors.

    Usage:
        Inject as `db: Session = Depends(get_db)` in FastAPI endpoints or
        dependencies (such as `require_admin`).

    Maintenance note for graduates:
        Routers/services should commit their own writes or roll back on error;
        this generator only manages session lifetime and cleanup.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()