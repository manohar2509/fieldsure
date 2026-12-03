"""Reuse the repository's real Postgres fixture; no second database harness."""
from tests.integrity.conftest import admin_url, db_url, engine  # noqa: F401
