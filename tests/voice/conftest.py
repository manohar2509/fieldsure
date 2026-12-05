"""Fixtures for the voice tests. The database fixtures come from the integrity tests."""
import uuid

import pytest
from sqlalchemy import create_engine, text

from tests.integrity.conftest import admin_url, conn, db_url, engine, fences  # noqa: F401


@pytest.fixture
def adk_url(admin_url):  # noqa: F811
    """ADK owns a separate database, never FieldSure's migrated business schema."""
    name = "adk_" + uuid.uuid4().hex[:10]
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield admin_url.rsplit("/", 1)[0] + "/" + name
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
