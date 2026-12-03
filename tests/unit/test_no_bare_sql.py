"""Queries are written with SQLAlchemy Core against db/tables.py, not as SQL strings.

Raw SQL is allowed only where it belongs: migrations (DDL) and the seed's one TRUNCATE.
This covers Core and the worker.
"""
import ast
import re
from pathlib import Path

CORE = Path("services/core")
ROOTS = (CORE, Path("services/worker"))
ALLOWED = (CORE / "db" / "migrations", CORE / "db" / "seed.py")
SQL_STRING = re.compile(r"\b(SELECT\s.+\sFROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b",
                        re.DOTALL)


def checked_files():
    for path in sorted(p for root in ROOTS for p in root.rglob("*.py")):
        if not any(path == a or a in path.parents for a in ALLOWED):
            yield path


def problems(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module == "sqlalchemy":
            found += [f"imports sqlalchemy.{a.name}" for a in node.names
                      if a.name in ("text",)]
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and SQL_STRING.search(node.value)):
            found.append(f"SQL string: {node.value[:40]!r}")
        if isinstance(node, ast.Attribute) and node.attr == "exec_driver_sql":
            found.append("exec_driver_sql")
    return found


def test_no_bare_sql_outside_migrations_and_seed():
    bad = {str(p): problems(p.read_text()) for p in checked_files()}
    assert {k: v for k, v in bad.items() if v} == {}


def test_the_check_catches_bare_sql():
    assert problems("from sqlalchemy import text\nq = text('x')") == ["imports sqlalchemy.text"]
    assert problems('q = "SELECT id FROM users"')
    assert problems('q = "INSERT INTO users VALUES (1)"')
    assert problems("conn.exec_driver_sql(q)") == ["exec_driver_sql"]
    assert problems('msg = "Select the part you want"') == []
