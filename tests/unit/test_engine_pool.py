from services.core.db.engine import make_engine

URL = "postgresql+psycopg://u:p@localhost:5432/db"


def test_the_pool_defaults_are_the_local_ones(monkeypatch):
    for name in ("DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_RECYCLE"):
        monkeypatch.delenv(name, raising=False)
    pool = make_engine(URL).pool
    assert (pool.size(), pool._max_overflow, pool._recycle) == (5, 5, 300)


def test_a_deployment_can_make_the_pool_small(monkeypatch):
    monkeypatch.setenv("DB_POOL_SIZE", "2")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "1")
    monkeypatch.setenv("DB_POOL_RECYCLE", "120")
    pool = make_engine(URL).pool
    assert (pool.size(), pool._max_overflow, pool._recycle) == (2, 1, 120)


def test_an_empty_setting_keeps_the_default(monkeypatch):
    monkeypatch.setenv("DB_POOL_SIZE", " ")
    assert make_engine(URL).pool.size() == 5


def test_pool_wait_is_bounded_and_invalid_unbounded_configuration_is_rejected(monkeypatch):
    import pytest

    monkeypatch.setenv("DB_POOL_TIMEOUT", "2")
    assert make_engine(URL).pool.timeout() == 2
    for name, value in (("DB_POOL_SIZE", "0"), ("DB_MAX_OVERFLOW", "-1"),
                        ("DB_POOL_TIMEOUT", "0")):
        with monkeypatch.context() as scoped:
            scoped.setenv(name, value)
            with pytest.raises(ValueError):
                make_engine(URL)
