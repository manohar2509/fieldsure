"""Applies schema.sql to a real Postgres and checks the guards. Needs Docker."""
from pathlib import Path

import psycopg
import pytest

pytestmark = pytest.mark.integrity
SCHEMA = Path("services/core/db/schema.sql").read_text()


@pytest.fixture(scope="module")
def conn():
    pg = pytest.importorskip("testcontainers.postgres")
    with pg.PostgresContainer("postgres:16") as c:
        url = c.get_connection_url().replace("+psycopg2", "").replace("postgresql://", "postgresql://")
        with psycopg.connect(url, autocommit=True) as cx:
            cx.execute(SCHEMA)
            yield cx


def test_schema_applies_and_blocks_negative_stock(conn):
    conn.execute("INSERT INTO warehouses VALUES ('V-17','Van 17','van')")
    conn.execute("INSERT INTO parts VALUES ('RF-410A','R410A gas','g',100,1,10000)")
    with pytest.raises(psycopg.Error):
        conn.execute("INSERT INTO inventory VALUES ('V-17','RF-410A',-1,0)")
    with pytest.raises(psycopg.Error):
        conn.execute("INSERT INTO inventory VALUES ('V-17','RF-410A',5,6)")
