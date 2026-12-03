"""resolve_part against the seeded catalogue on a real Postgres."""

import pytest

from services.core.domain.contracts import (
    ResolvePart,
)
from services.core.workflows import tools
from tests.integrity.helpers import ctx

pytestmark = pytest.mark.integrity


@pytest.mark.parametrize("spoken,part", [
    ("gas", "RF-410A"), ("  GAS!  ", "RF-410A"), ("410 gas", "RF-410A"), ("R410A", "RF-410A"),
    ("pressure sensor", "PT-01"), ("Pressure   Wala Sensor", "PT-01"),
    ("valve", "EV-01"), ("EEV", "EV-01"), ("PT-01", "PT-01"), ("expansion valve", "EV-01"),
])
def test_resolve_exact_names(conn, spoken, part):
    r = tools.resolve_part(conn, ResolvePart(ctx=ctx(), spoken_name=spoken), serial_no="VRF-02")
    assert r.status == "resolved" and [c.part_id for c in r.candidates] == [part]


def test_resolve_loose_name_is_a_question_not_a_guess(conn):
    r = tools.resolve_part(conn, ResolvePart(ctx=ctx(), spoken_name="sensor"))
    assert r.status == "ambiguous"
    assert {c.part_id for c in r.candidates} == {"PT-01", "PT-S", "PT-D"}


def test_resolve_unknown_and_empty(conn):
    assert tools.resolve_part(conn, ResolvePart(ctx=ctx(), spoken_name="compressor")).status == "unknown"
    assert tools.resolve_part(conn, ResolvePart(ctx=ctx(), spoken_name=" ?! ")).status == "unknown"
