"""Shared fixtures for tests that need a real Postgres.

Set FIELDSURE_TEST_PG_ADMIN_URL (for example postgresql+psycopg://user@127.0.0.1:5545/postgres)
to use an existing server; each test module gets its own fresh database. Without it, a
Postgres 16 container is started with testcontainers, which needs Docker.
"""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, text

from services.core.db import seed
from services.core.db.engine import migrate
from services.core.domain.state.fences import InMemoryFences


def _server_urls():
    admin = os.environ.get("FIELDSURE_TEST_PG_ADMIN_URL")
    if admin:
        yield admin
        return
    pg = pytest.importorskip("testcontainers.postgres")
    with pg.PostgresContainer("postgres:16") as c:
        host, port = c.get_container_host_ip(), c.get_exposed_port(5432)
        yield f"postgresql+psycopg://{c.username}:{c.password}@{host}:{port}/{c.dbname}"


@pytest.fixture(scope="session")
def admin_url():
    yield from _server_urls()


@pytest.fixture(scope="module")
def db_url(admin_url):
    """A fresh, migrated database for one test module."""
    name = "fs_" + uuid.uuid4().hex[:10]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = admin_url.rsplit("/", 1)[0] + "/" + name
    migrate(url)
    yield url
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="module")
def engine(db_url):
    eng = create_engine(db_url)
    yield eng
    eng.dispose()


@pytest.fixture()
def conn(engine):
    """A connection with the demo fixture loaded, rolled back after the test."""
    with engine.connect() as c:
        with c.begin():
            seed.reset(c)
        tx = c.begin()
        try:
            yield c
        finally:
            tx.rollback()


@pytest.fixture()
def fences():
    """In-memory fences with T-17 on session s1."""
    f = InMemoryFences()
    f.open_session("T-17", "s1")
    return f
