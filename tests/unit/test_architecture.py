"""Layer rules from docs/architecture.md, checked by reading the imports.

domain    pure logic, models and vocabulary. No database, no web, no Google libraries.
db        engine, tables, SQL repositories, migrations. Knows domain. No web.
workflows use cases. Knows domain and db. No web, no Google libraries.
app       HTTP. Calls workflows. No SQL.

The worker (services/worker) follows the same idea. Its layers:
erp           the ERP adapters. No web, no SQL, no Google libraries.
stock         the stock mirror. Knows erp and the Core db. No web, no Google libraries.
platform      how callers are checked. The interface knows nothing of Google, web or SQL.
platform/gcp  the only place a Google library may be imported (CLAUDE.md, portability).
http          main, deps, lifespan and routes. No Google libraries, no driver imports.
The worker may use Core's db and domain, never Core's app, workflows or voice. Core never uses
the worker.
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


WORKER = Path("services/worker")
WORKER_ONLY_CORE_DB_AND_DOMAIN = ("services.core.app", "services.core.workflows",
                                  "services.core.voice", "services.core.understanding")
WORKER_HTTP = ("services.worker.routes", "services.worker.deps", "services.worker.lifespan",
               "services.worker.main")
WORKER_FORBIDDEN = {
    "erp": (*WEB, *GOOGLE, *DATABASE, *WORKER_ONLY_CORE_DB_AND_DOMAIN, "services.worker.stock",
            "services.worker.platform", *WORKER_HTTP),
    "stock": (*WEB, *GOOGLE, *WORKER_ONLY_CORE_DB_AND_DOMAIN, "services.worker.platform",
              *WORKER_HTTP),
    "platform": (*WEB, *GOOGLE, *DATABASE, *WORKER_ONLY_CORE_DB_AND_DOMAIN, "services.core",
                 "services.worker.erp", "services.worker.stock", *WORKER_HTTP),
    "platform/gcp": (*WEB, *DATABASE, *WORKER_ONLY_CORE_DB_AND_DOMAIN, "services.core",
                     "services.worker.erp", "services.worker.stock", *WORKER_HTTP),
    "http": (*GOOGLE, "psycopg", "alembic", *WORKER_ONLY_CORE_DB_AND_DOMAIN),
}


def worker_files(layer: str) -> list[Path]:
    if layer == "http":
        return sorted([*WORKER.glob("*.py"), *(WORKER / "routes").rglob("*.py")])
    folder = WORKER / layer
    files = sorted(folder.rglob("*.py"))
    if layer == "platform":
        return [f for f in files if (WORKER / "platform" / "gcp") not in f.parents]
    return files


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
            if is_forbidden(module, FORBIDDEN[layer]):
                bad.append(f"{path} imports {module}")
    return bad


def is_forbidden(module: str, forbidden: tuple[str, ...]) -> bool:
    return any(module == f or module.startswith(f + ".") for f in forbidden)


def worker_violations(layer: str) -> list[str]:
    return [f"{path} imports {module}" for path in worker_files(layer)
            for module in imported_modules(path) if is_forbidden(module, WORKER_FORBIDDEN[layer])]


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_imports(layer):
    assert violations(layer) == []


@pytest.mark.parametrize("layer", sorted(WORKER_FORBIDDEN))
def test_worker_layer_imports(layer):
    assert worker_files(layer), f"no files found for worker layer {layer}"
    assert worker_violations(layer) == []


def test_core_does_not_import_the_worker():
    bad = [f"{p} imports {m}" for p in sorted(CORE.rglob("*.py")) for m in imported_modules(p)
           if is_forbidden(m, ("services.worker",))]
    assert bad == []


def test_google_libraries_stay_in_platform_gcp():
    allowed = WORKER / "platform" / "gcp"
    bad = [f"{p} imports {m}" for p in sorted(WORKER.rglob("*.py")) if allowed not in p.parents
           for m in imported_modules(p) if is_forbidden(m, GOOGLE)]
    assert bad == []


def test_the_rules_actually_catch_a_violation(tmp_path):
    sample = tmp_path / "x.py"
    sample.write_text("import sqlalchemy\nfrom services.core.db import engine\n")
    assert imported_modules(sample) == {"sqlalchemy", "services.core.db"}


def test_the_worker_rules_catch_a_violation(tmp_path):
    sample = tmp_path / "x.py"
    sample.write_text("from google.oauth2 import id_token\nfrom services.core.workflows import tools\n")
    found = imported_modules(sample)
    assert is_forbidden("google.oauth2", GOOGLE)
    assert any(is_forbidden(m, WORKER_FORBIDDEN["stock"]) for m in found)
    assert not is_forbidden("services.core.db.tables", WORKER_FORBIDDEN["stock"])
