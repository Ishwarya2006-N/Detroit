"""SQLAlchemy 2.0 database engine, session management, and declarative base."""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings

_FALLBACK_SQLITE_PATH = Path(__file__).resolve().parent.parent / "mediaudit_local_fallback.db"


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy 2.0 ORM models."""


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None
_active_url: str | None = None
_is_postgres_active: bool = False


def normalize_database_url(raw_url: str) -> str:
    """Normalize postgresql:// URLs to use the psycopg3 driver."""
    trimmed = raw_url.strip()
    if trimmed.startswith("postgresql://"):
        return trimmed.replace("postgresql://", "postgresql+psycopg://", 1)
    if trimmed.startswith("postgres://"):
        return trimmed.replace("postgres://", "postgresql+psycopg://", 1)
    return trimmed


def _build_engine(url: str, echo: bool = False) -> Engine:
    normalized = normalize_database_url(url)
    if normalized.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
        if normalized.endswith(":memory:"):
            engine = create_engine(
                normalized,
                echo=echo,
                connect_args=connect_args,
                poolclass=StaticPool,
            )
        else:
            engine = create_engine(
                normalized,
                echo=echo,
                connect_args=connect_args,
            )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    return create_engine(
        normalized,
        echo=echo,
        pool_pre_ping=True,
    )


def get_effective_database_url() -> tuple[str, bool]:
    """Return (effective_url, is_postgresql_configured)."""
    settings = get_settings()
    if settings.database_url and settings.database_url.strip():
        normalized = normalize_database_url(settings.database_url)
        return normalized, normalized.startswith("postgresql")
    fallback_url = f"sqlite+pysqlite:///{_FALLBACK_SQLITE_PATH.as_posix()}"
    return fallback_url, False


def configure_database_for_url(url: str, echo: bool = False) -> Engine:
    """Reconfigure the active SQLAlchemy engine and session factory (used for startup or tests)."""
    global _engine, _SessionLocal, _active_url, _is_postgres_active
    if _engine is not None:
        _engine.dispose()

    normalized = normalize_database_url(url)
    _engine = _build_engine(normalized, echo=echo)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    _active_url = normalized
    _is_postgres_active = normalized.startswith("postgresql")
    return _engine


def get_engine() -> Engine:
    """Return the active SQLAlchemy engine, initializing lazily from settings."""
    global _engine
    if _engine is None:
        settings = get_settings()
        url, _ = get_effective_database_url()
        configure_database_for_url(url, echo=settings.sql_echo)
    assert _engine is not None
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the active sessionmaker factory."""
    if _SessionLocal is None:
        get_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def init_db(force_create_all: bool = False) -> None:
    """Import ORM models and create tables when using SQLite fallback/test DB or forced init."""
    import app.models  # noqa: F401

    engine = get_engine()
    if force_create_all or not _is_postgres_active:
        Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    if _engine is None:
        init_db()
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()


def get_storage_status() -> dict[str, object]:
    """Return accurate database backend metadata without exposing credentials."""
    if _engine is None:
        url, is_pg = get_effective_database_url()
        dialect = "postgresql" if is_pg else "sqlite"
    else:
        is_pg = _is_postgres_active
        dialect = _engine.dialect.name

    if is_pg:
        return {
            "storage_mode": "postgresql",
            "database_dialect": dialect,
            "is_postgresql_configured": True,
            "storage_notice": (
                "Persistent PostgreSQL database is configured via DATABASE_URL. "
                "Audited bills, findings, reviewer decisions, insurance evaluations, and dispute letters persist across restarts."
            ),
        }

    return {
        "storage_mode": "sqlite_fallback",
        "database_dialect": dialect,
        "is_postgresql_configured": False,
        "storage_notice": (
            "PostgreSQL DATABASE_URL is not configured in backend/.env; running on local SQLite fallback storage. "
            "Configure DATABASE_URL and run 'alembic upgrade head' for PostgreSQL persistence."
        ),
    }


def check_database_connection() -> tuple[bool, str]:
    """Run a lightweight SELECT 1 check against the configured engine."""
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, "connected"
    except Exception:
        return False, "unreachable"
