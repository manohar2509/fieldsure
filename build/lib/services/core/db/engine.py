"""Engine and migration helpers. The database is reached only through DATABASE_URL."""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import Engine, create_engine

ALEMBIC_INI = Path(__file__).resolve().parent / "alembic.ini"


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or database_url(), pool_pre_ping=True, pool_size=5, max_overflow=5)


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
