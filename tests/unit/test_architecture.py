"""Layer rules from docs/architecture.md, checked by reading the imports.

domain    pure logic, models and vocabulary. No database, no web, no Google libraries.
db        engine, tables, SQL repositories, migrations. Knows domain. No web.
workflows use cases. Knows domain and db. No web, no Google libraries.
app       HTTP. Calls workflows. No SQL.
"""
import ast
from pathlib import Path

import pytest

CORE = Path("services/core")
WEB = ("fastapi", "starlette", "uvicorn")
GOOGLE = ("google",)
DATABASE = ("sqlalchemy", "psycopg", "alembic")

FORBIDDEN = {
    "domain": (*WEB, *GOOGLE, *DATABASE, "services.core.db", "services.core.workflows",
               "services.core.app"),
    "db": (*WEB, *GOOGLE, "services.core.workflows", "services.core.app"),
    "workflows": (*WEB, *GOOGLE, "services.core.app"),
    "app": (*GOOGLE, "psycopg", "alembic"),
}


def imported_modules(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
    return found


def violations(layer: str) -> list[str]:
    bad = []
    for path in sorted((CORE / layer).rglob("*.py")):
        for module in imported_modules(path):
            if any(module == f or module.startswith(f + ".") for f in FORBIDDEN[layer]):
                bad.append(f"{path} imports {module}")
    return bad


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_imports(layer):
    assert violations(layer) == []


def test_the_rules_actually_catch_a_violation(tmp_path):
    sample = tmp_path / "x.py"
    sample.write_text("import sqlalchemy\nfrom services.core.db import engine\n")
    assert imported_modules(sample) == {"sqlalchemy", "services.core.db"}
