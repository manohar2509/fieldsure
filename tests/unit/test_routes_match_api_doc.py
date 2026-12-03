"""The routes the app serves must match docs/api.md, so the doc and the code cannot drift."""
import re
from pathlib import Path

from services.core.app.main import create_app

API_DOC = Path("docs/api.md").read_text()

# Documented but not built yet. Remove an entry here when its route is built.
NOT_BUILT_YET = {
    ("WS", "/v1/voice"),             # Voice agent
    ("GET", "/v1/reports/{}"),       # M4
    ("POST", "/v1/admin/reset"),     # M1 Core follow-up
    ("POST", "/v1/admin/stress/{}"),  # M3
}


def shape(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


def documented_core_routes() -> set[tuple[str, str]]:
    core = API_DOC.split("## fieldsure-worker")[0]
    return {(m, shape(p)) for m, p in re.findall(r"\|\s*(GET|POST|WS)\s*\|\s*`([^`]+)`", core)}


def served_routes() -> set[tuple[str, str]]:
    """Read the routes from the OpenAPI schema, which is complete however routers are mounted."""
    paths = create_app().openapi()["paths"]
    served = {(method.upper(), shape(path)) for path, ops in paths.items() for method in ops}
    return {r for r in served if r[1].startswith(("/v1", "/healthz"))}


def test_every_served_route_is_documented():
    undocumented = served_routes() - documented_core_routes()
    assert not undocumented, f"add these to docs/api.md: {sorted(undocumented)}"


def test_documented_routes_are_served_unless_listed_as_not_built():
    documented = documented_core_routes()
    missing = documented - served_routes()
    assert missing == NOT_BUILT_YET, (
        f"built since the list was written: {sorted(NOT_BUILT_YET - missing)}; "
        f"documented but neither built nor listed: {sorted(missing - NOT_BUILT_YET)}")
