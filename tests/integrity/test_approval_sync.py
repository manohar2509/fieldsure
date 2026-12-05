"""What the technician screen reads after a manager decides, on a real base and Postgres.

The screen reloads from three reads (job list, job context, draft) when an event arrives. These
tests pin the base side of that: the reads agree, the version rule holds, an event arrives only
after its change is readable, and the one change that has no event (a confirmation window closing
by the clock) is visible to a plain read. Scenario names match docs/runbook.md.
"""

import threading

import httpx
import pytest
from sqlalchemy import func, select, text

from services.core.app.auth import issue_token
from services.core.db import seed
from services.core.db.repo import sessions
from services.core.db.repo.sessions import PgFences
from services.core.db.tables import approvals
from services.core.domain.contracts import DraftLine, PrepareConfirmation, RequestApproval
from services.core.workflows import tools
from tests.integrity.helpers import ctx, patch
from tests.integrity.test_events_sse import (
    read_event,
    server,  # noqa: F401  (the fixture, found by name)
)

pytestmark = pytest.mark.integrity


def headers(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role)}"}


@pytest.fixture()
def base(request):
    return request.getfixturevalue("server")


@pytest.fixture()
def waiting(engine, base):
    """A draft with a manager request open, as the technician left it."""
    with engine.begin() as conn:
        seed.reset(conn)
        sessions.open_session(conn, "T-17", "sync")
        draft = patch(
            conn,
            PgFences(conn),
            session="sync",
            add=[
                DraftLine(part_id="PT-01", qty=1, warehouse_id="DEPOT-MADHAPUR"),
                DraftLine(part_id="RF-410A", qty=2000, warehouse_id="V-17"),
            ],
        )
        request = RequestApproval(ctx=ctx(draft.draft_id, draft.version, session="sync"))
        assert tools.request_approval(conn, "T-17", "WO-4412", request, PgFences(conn)).ok
    return draft


def decide(base, draft, decision="approved", version=None, user="M-03"):
    return httpx.post(
        f"{base}/v1/drafts/{draft.draft_id}/approve",
        headers=headers(user, "manager"),
        json={
            "version": version or draft.version,
            "hash": draft.canonical_hash,
            "decision": decision,
        },
    )


def reads(base, draft):
    """The three reads the technician screen makes after an event."""
    tech = headers("T-17", "technician")
    listing = next(
        j
        for j in httpx.get(f"{base}/v1/jobs", headers=tech).json()
        if j["work_order_id"] == "WO-4412"
    )
    context = httpx.get(f"{base}/v1/jobs/WO-4412", headers=tech).json()
    view = httpx.get(f"{base}/v1/drafts/{draft.draft_id}", headers=tech).json()
    return listing, context, view


def ops_counts(base):
    response = httpx.get(f"{base}/v1/dashboard", headers=headers("O-01", "ops"))
    assert response.status_code == 200
    return response.json()["ops"]["jobs_by_state"]


def test_s1_approval_is_the_same_in_all_three_reads_and_keeps_the_version(waiting, base):
    assert ops_counts(base)["waiting_on_manager"] == 1
    before = reads(base, waiting)
    assert {r["phase"] for r in (before[0], before[1], before[2])} == {"AWAITING_APPROVAL"}
    assert decide(base, waiting).status_code == 200
    listing, context, view = reads(base, waiting)
    assert ops_counts(base)["waiting_on_manager"] == 0
    assert listing["phase"] == context["phase"] == view["phase"] == "APPROVED"
    assert listing["draft_id"] == context["draft_id"] == view["draft_id"] == waiting.draft_id
    # An approval is a new fact about the same version: the screen must accept an equal version.
    assert (
        listing["draft_version"] == context["draft_version"] == view["version"] == waiting.version
    )
    assert view["approvals"][-1]["decision"] == "approved"


def test_s4_reject_returns_to_drafting_and_cannot_be_flipped(waiting, base):
    assert ops_counts(base)["waiting_on_manager"] == 1
    assert decide(base, waiting, "rejected").status_code == 200
    assert ops_counts(base)["waiting_on_manager"] == 0
    listing, context, view = reads(base, waiting)
    assert listing["phase"] == context["phase"] == view["phase"] == "DRAFTING"
    assert view["approvals"][-1]["decision"] == "rejected"
    flipped = decide(base, waiting, "approved")
    assert flipped.status_code == 409 and flipped.json()["code"] == "ILLEGAL_STATE"
    assert reads(base, waiting)[2]["phase"] == "DRAFTING"


def test_s5_correction_voids_the_approval_and_the_old_card_is_stale(waiting, base, engine):
    assert decide(base, waiting).status_code == 200
    with engine.begin() as conn:
        changed = patch(
            conn,
            PgFences(conn),
            session="sync",
            draft_id=waiting.draft_id,
            version=waiting.version,
            set_qty={"RF-410A": 1000},
        )
    assert changed.version == waiting.version + 1
    listing, context, view = reads(base, waiting)
    assert (
        listing["draft_version"] == context["draft_version"] == view["version"] == changed.version
    )
    assert view["phase"] != "APPROVED" and listing["phase"] == context["phase"] == view["phase"]
    assert all(a["superseded"] for a in view["approvals"] if a["decision"] == "approved")
    stale = decide(base, waiting, version=waiting.version)
    assert stale.status_code == 409 and stale.json()["code"] == "STALE_VERSION"


def test_s6_two_quick_approvals_make_one_decision(waiting, base, engine):
    results = []

    def go():
        results.append(decide(base, waiting))

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert [r.status_code for r in results] == [200, 200]
    with engine.connect() as conn:
        count = conn.execute(
            select(func.count())
            .select_from(approvals)
            .where(approvals.c.draft_id == waiting.draft_id)
        ).scalar_one()
    assert count == 1
    assert reads(base, waiting)[2]["phase"] == "APPROVED"


def test_s7_approval_for_an_older_version_is_refused_not_applied_late(waiting, base, engine):
    with engine.begin() as conn:
        patch(
            conn,
            PgFences(conn),
            session="sync",
            draft_id=waiting.draft_id,
            version=waiting.version,
            set_qty={"RF-410A": 1500},
        )
    late = decide(base, waiting)
    assert late.status_code == 409 and late.json()["code"] == "STALE_VERSION"
    assert late.json()["current_version"] == waiting.version + 1
    with engine.connect() as conn:
        assert (
            conn.execute(
                select(func.count())
                .select_from(approvals)
                .where(approvals.c.draft_id == waiting.draft_id)
            ).scalar_one()
            == 0
        )


def test_s8_event_arrives_only_after_the_change_is_readable(waiting, base):
    with httpx.stream(
        "GET", base + "/v1/events", headers=headers("T-17", "technician"), timeout=10
    ) as stream:
        assert decide(base, waiting).status_code == 200
        event = read_event(stream, "approval.decided")
    assert event["draft_id"] == waiting.draft_id and event["version"] == waiting.version
    # The screen reloads when it sees the event; that read must already show the decision.
    assert reads(base, waiting)[2]["phase"] == "APPROVED"


def test_s10_two_tabs_and_a_refreshed_token_all_get_the_event(waiting, base):
    first = headers("T-17", "technician")
    # A renewed token is a different token for the same person: its stream sees the same events.
    second = {"Authorization": f"Bearer {issue_token('T-17', 'technician', ttl_seconds=900)}"}
    with (
        httpx.stream("GET", base + "/v1/events", headers=first, timeout=10) as one,
        httpx.stream("GET", base + "/v1/events", headers=second, timeout=10) as two,
    ):
        assert decide(base, waiting).status_code == 200
        assert read_event(one, "approval.decided")["draft_id"] == waiting.draft_id
        assert read_event(two, "approval.decided")["draft_id"] == waiting.draft_id


def test_s11_window_closing_by_the_clock_has_no_event_but_a_plain_read_shows_it(
    waiting, base, engine
):
    assert decide(base, waiting).status_code == 200
    with engine.begin() as conn:
        opened = tools.prepare_confirmation(
            conn,
            "T-17",
            "WO-4412",
            PrepareConfirmation(ctx=ctx(waiting.draft_id, waiting.version, session="sync")),
            PgFences(conn),
        )
        assert opened.ok
    listing, _, view = reads(base, waiting)
    assert view["phase"] == "READING_BACK" and view["confirmation"]["state"] == "opened"
    assert listing["phase"] == "READING_BACK"
    assert ops_counts(base)["waiting_for_confirmation"] == 1
    with engine.begin() as conn:
        conn.execute(text("UPDATE confirmations SET expires_at = now() - interval '1 second'"))
    listing, context, view = reads(base, waiting)
    assert view["confirmation"] is None
    assert listing["phase"] == context["phase"] == view["phase"] == "APPROVED"
    assert ops_counts(base)["waiting_for_confirmation"] == 0
    assert ops_counts(base)["waiting_on_manager"] == 0
