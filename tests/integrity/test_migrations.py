"""The baseline and later revisions apply, downgrade and re-apply cleanly."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integrity


def test_migration_created_core_tables(conn):
    names = {r[0] for r in conn.execute(text(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"))}
    assert {"drafts", "operations", "outbox", "inventory", "alembic_version"} <= names


def test_stock_guards_still_hold_after_migration(conn):
    with pytest.raises(IntegrityError):
        conn.execute(text("INSERT INTO inventory VALUES ('V-17', 'EV-01', 5, 6)"))


@pytest.fixture()
def blank_db(admin_url):
    import uuid

    from sqlalchemy import create_engine

    name = "fs_mig_" + uuid.uuid4().hex[:8]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = admin_url.rsplit("/", 1)[0] + "/" + name
    yield url
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def tables(url):
    from sqlalchemy import create_engine

    eng = create_engine(url)
    with eng.connect() as c:
        names = {r[0] for r in c.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"))}
    eng.dispose()
    return names


def test_database_that_already_has_schema_sql_still_migrates(blank_db):
    """docker compose applies schema.sql at creation. The baseline must not apply it twice."""
    from pathlib import Path

    import psycopg

    from services.core.db.engine import migrate

    with psycopg.connect(blank_db.replace("+psycopg", ""), autocommit=True) as cx:
        cx.execute(Path("services/core/db/schema.sql").read_text())
    assert "live_sessions" not in tables(blank_db)
    migrate(blank_db)
    assert {"live_sessions", "equipment_parts"} <= tables(blank_db)


def test_downgrade_to_baseline_and_upgrade_again(blank_db):
    from alembic import command
    from alembic.config import Config

    from services.core.db.engine import ALEMBIC_INI, migrate

    migrate(blank_db)
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", blank_db)
    command.downgrade(cfg, "0001")
    names = tables(blank_db)
    assert "live_sessions" not in names and "equipment_parts" not in names and "drafts" in names
    migrate(blank_db)
    assert {"live_sessions", "equipment_parts"} <= tables(blank_db)
