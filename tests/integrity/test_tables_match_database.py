"""db/tables.py must describe the migrated database exactly, so queries built on it are real."""
import pytest
import sqlalchemy as sa

from services.core.db.tables import metadata

pytestmark = pytest.mark.integrity


def kind(column_type: sa.types.TypeEngine) -> str:
    """A coarse family, so text vs TEXT or int4 vs int8 differences do not matter but a wrong
    family (text where the database has a date) does."""
    for family, types in [
        ("json", (sa.JSON,)), ("uuid", (sa.Uuid,)), ("array", (sa.ARRAY,)),
        ("bool", (sa.Boolean,)), ("integer", (sa.Integer, sa.BigInteger, sa.SmallInteger)),
        ("float", (sa.Float, sa.Numeric)), ("date", (sa.Date,)), ("timestamp", (sa.DateTime,)),
        ("text", (sa.String,)),
    ]:
        if isinstance(column_type, types):
            return family
    return type(column_type).__name__


@pytest.fixture(scope="module")
def reflected(engine):
    meta = sa.MetaData()
    meta.reflect(bind=engine)
    return meta


def test_every_database_table_is_defined(reflected):
    in_db = set(reflected.tables) - {"alembic_version"}
    assert in_db == set(metadata.tables), (
        f"missing in tables.py: {sorted(in_db - set(metadata.tables))}; "
        f"not in the database: {sorted(set(metadata.tables) - in_db)}")


@pytest.mark.parametrize("name", sorted(metadata.tables))
def test_columns_nullability_keys_and_types_match(reflected, name):
    ours, theirs = metadata.tables[name], reflected.tables[name]
    assert {c.name for c in ours.columns} == {c.name for c in theirs.columns}
    for column in ours.columns:
        real = theirs.columns[column.name]
        assert column.nullable == real.nullable, f"{name}.{column.name} nullable"
        assert kind(column.type) == kind(real.type), f"{name}.{column.name} type"
    assert {c.name for c in ours.primary_key} == {c.name for c in theirs.primary_key}
