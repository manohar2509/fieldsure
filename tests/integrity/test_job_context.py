"""get_job_context on a real Postgres."""

import pytest

from services.core.domain.contracts import (
    ErrorCode,
    ToolError,
)
from services.core.workflows import tools
from tests.integrity.helpers import WO, first_draft

pytestmark = pytest.mark.integrity


def test_job_context_for_assigned_technician(conn):
    r = tools.get_job_context(conn, "T-17", WO)
    assert r.ok and r.serial_no == "VRF-02" and r.contract_id == "C7"
    assert r.tech_cap_paise == 300000 and r.client_preapproval_cap_paise == 800000
    cov = {c.part_id: c.covered for c in r.coverage}
    assert cov["RF-410A"] is False and cov["PT-01"] is True
    stock = {(s.warehouse_id, s.part_id): s.available for s in r.stock}
    assert stock[("V-17", "RF-410A")] == 5000 and stock[("DEPOT-MADHAPUR", "PT-01")] == 1
    assert r.phase == "IDLE" and r.draft_id is None
    assert "apply_draft_patch" in r.allowed_tools and "prepare_confirmation" not in r.allowed_tools


def test_job_context_hides_other_technicians_jobs(conn):
    r = tools.get_job_context(conn, "T-22", WO)
    assert isinstance(r, ToolError) and r.code is ErrorCode.NOT_ASSIGNED


def test_job_context_unknown_job_looks_the_same_as_not_assigned(conn):
    r = tools.get_job_context(conn, "T-17", "WO-0000")
    assert isinstance(r, ToolError) and r.code is ErrorCode.NOT_ASSIGNED


def test_manager_can_read_any_job(conn):
    assert tools.get_job_context(conn, "M-03", WO).ok


def test_job_context_reports_open_draft_and_phase(conn, fences):
    d = first_draft(conn, fences)
    r = tools.get_job_context(conn, "T-17", WO)
    assert r.draft_id == d.draft_id and r.draft_version == 1 and r.phase == "DRAFTING"
