"""Database engine, session and migration helpers."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from reconx.core.errors import DatabaseError
from reconx.utils.logging import get_logger

log = get_logger(__name__)

_ENGINES: dict[str, Engine] = {}
_FACTORIES: dict[str, sessionmaker[Session]] = {}
_LOCK = threading.RLock()


def migrations_dir() -> Path:
    return Path(__file__).resolve().parent / "migrations"


def _is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


def get_engine(url: str, busy_timeout_ms: int = 30000) -> Engine:
    """Return a cached engine for ``url``."""
    with _LOCK:
        engine = _ENGINES.get(url)
        if engine is not None:
            return engine
        kwargs: dict = {"future": True}
        if _is_sqlite(url):
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": busy_timeout_ms / 1000}
        try:
            engine = create_engine(url, **kwargs)
        except Exception as exc:  # noqa: BLE001
            raise DatabaseError(f"Cannot create database engine: {exc}") from exc

        if _is_sqlite(url):

            @event.listens_for(engine, "connect")
            def _sqlite_pragmas(dbapi_connection, _record):  # noqa: ANN001
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.close()

        _ENGINES[url] = engine
        _FACTORIES[url] = sessionmaker(bind=engine, expire_on_commit=False, future=True)
        return engine


def get_sessionmaker(url: str, busy_timeout_ms: int = 30000) -> sessionmaker[Session]:
    get_engine(url, busy_timeout_ms)
    return _FACTORIES[url]


@contextmanager
def session_scope(url: str, busy_timeout_ms: int = 30000) -> Iterator[Session]:
    """Short-lived session with commit/rollback handling."""
    factory = get_sessionmaker(url, busy_timeout_ms)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _alembic_config(url: str) -> AlembicConfig:
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(migrations_dir()))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def init_db(url: str, busy_timeout_ms: int = 30000) -> None:
    """Create the database file (if needed) and run all migrations."""
    if _is_sqlite(url):
        prefix = "sqlite:///"
        if url.startswith(prefix):
            db_path = Path(url[len(prefix) :])
            if str(db_path) not in {"", ":memory:"}:
                db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        command.upgrade(_alembic_config(url), "head")
    except Exception as exc:  # noqa: BLE001
        raise DatabaseError(f"Database migration failed: {exc}") from exc
    get_engine(url, busy_timeout_ms)
    log.debug("database ready at %s", url)


def migration_state(url: str) -> tuple[str | None, str | None]:
    """Return (current_revision, head_revision)."""
    head = ScriptDirectory.from_config(_alembic_config(url)).get_current_head()
    try:
        engine = get_engine(url)
        with engine.connect() as conn:
            current = MigrationContext.configure(conn).get_current_revision()
    except Exception:  # noqa: BLE001
        current = None
    return current, head


def check_connection(url: str) -> None:
    try:
        engine = get_engine(url)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        raise DatabaseError(f"Cannot connect to database: {exc}") from exc


def reset_engine_cache() -> None:
    """Testing helper: drop cached engines and dispose them."""
    with _LOCK:
        for engine in _ENGINES.values():
            engine.dispose()
        _ENGINES.clear()
        _FACTORIES.clear()
