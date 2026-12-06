"""Engine and migration helpers. The database is reached only through DATABASE_URL."""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from sqlalchemy import Engine, create_engine, event

ALEMBIC_INI = Path(__file__).resolve().parent / "alembic.ini"


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw else default


def make_engine(url: str | None = None) -> Engine:
    """One pool per process. A small database allows few connections in all, and every Cloud Run
    instance keeps its pool open while it lives, so a deployment sets DB_POOL_SIZE and
    DB_MAX_OVERFLOW low. Connections older than DB_POOL_RECYCLE seconds are replaced on checkout."""
    size = _int_env("DB_POOL_SIZE", 5)
    overflow = _int_env("DB_MAX_OVERFLOW", 5)
    timeout = _int_env("DB_POOL_TIMEOUT", 5)
    if size < 1 or overflow < 0 or timeout < 1:
        raise ValueError("Database pool size and timeout must be positive; overflow nonnegative")
    engine = create_engine(
        url or database_url(),
        pool_pre_ping=True,
        pool_size=size,
        max_overflow=overflow,
        pool_timeout=timeout,
        connect_args={"connect_timeout": 5, "application_name":
                      os.environ.get("K_SERVICE", "fieldsure")[:63],
                      "options": "-c idle_session_timeout=60000 -c tcp_keepalives_idle=60 "
                      "-c tcp_keepalives_interval=15 -c tcp_keepalives_count=4"},
        pool_recycle=_int_env("DB_POOL_RECYCLE", 300),
    )

    @event.listens_for(engine, "checkout")
    def checkout(connection, record, proxy):
        record.info["checked_out_at"] = time.monotonic()

    @event.listens_for(engine, "checkin")
    def checkin(connection, record):
        start = record.info.pop("checked_out_at", None)
        if start is not None and (elapsed := time.monotonic() - start) >= 2:
            logging.getLogger(__name__).warning(
                "Database connection held %.3fs service=%s pool=%s",
                elapsed, os.environ.get("K_SERVICE", "local"), engine.pool.status())

    return engine


def migrate(url: str | None = None, revision: str = "head") -> None:
    """Run Alembic migrations up to `revision` against `url`."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", (url or database_url()).replace("%", "%%"))
    command.upgrade(cfg, revision)


if __name__ == "__main__":
    migrate()
    print("database is at the latest revision")
