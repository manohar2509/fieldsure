"""The service report on real Postgres (change request 40)."""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from services.core.app.auth import issue_token
from services.core.app.main import create_app
from services.core.db import seed
from services.core.db.tables import (
    audit_log,
    drafts,
    report_links,
    report_photos,
    work_orders,
)
from services.core.domain import service_report as sr
from services.core.platform.photos import InMemoryPhotoStore
from services.core.workflows import service_report as wf
from tests.integrity.test_m4_lifecycle import _authorise

pytestmark = pytest.mark.integrity
KEY = "service-report-key-0123456789-abcdefghij"
JPEG = b"\xff\xd8\xff\xe0" + b"1" * 50
PNG = b"\x89PNG\r\n\x1a\n" + b"2" * 50
SIG = "data:image/png;base64,iVBORw0KGgo="


def auth(user, role):
    return {"Authorization": f"Bearer {issue_token(user, role, key=KEY)}"}


TECH, OTHER = auth("T-17", "technician"), auth("T-22", "technician")
MANAGER, OPS = auth("M-03", "manager"), auth("O-01", "ops")
REPORT = "/v1/reports/WO-4412"


@pytest.fixture()
def client(db_url, engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SIGNING_KEY", KEY)
    with engine.begin() as c:
        seed.reset(c)
    with TestClient(create_app()) as c:
        c.app.state.photo_store = InMemoryPhotoStore()
        yield c


@pytest.fixture()
def authorised(client, engine):
    _authorise(engine)
    return client


def notes(client, version, text="Cleaned the coil", who=TECH):
    return client.post(f"{REPORT}/notes", json={"expected_version": version, "notes": text},
                       headers=who)


def photo(client, kind="before", data=JPEG, who=TECH):
    return client.post(f"{REPORT}/photos?kind={kind}", content=data, headers=who)


def signoff(client, version, name="Asha Rao", kind="typed", data="Asha Rao", who=TECH):
    return client.post(f"{REPORT}/signoff", headers=who, json={
        "expected_version": version, "name": name, "signature_kind": kind,
        "signature_data": data})


def link(client, hours=24):
    reply = client.post("/v1/admin/reports/WO-4412/links", json={"hours": hours}, headers=OPS)
    assert reply.status_code == 200, reply.text
    return reply.json()


def public(client, token):
    return client.get(f"/v1/public/reports/{token}")


# ---- notes -----------------------------------------------------------------------------------


def test_technician_saves_notes_and_the_report_shows_them(authorised):
    reply = notes(authorised, 0)
    assert reply.status_code == 200 and reply.json()["report_version"] == 2
    body = authorised.get(REPORT, headers=OPS).json()
    assert body["notes"] == "Cleaned the coil" and body["report_version"] == 2
    assert body["signoff"] is None and body["photos"] == []


def test_stale_notes_are_refused_and_nothing_is_overwritten(authorised):
    assert notes(authorised, 0).status_code == 200
    stale = notes(authorised, 0, "other text")
    assert stale.status_code == 409 and stale.json()["code"] == "STALE_VERSION"
    assert authorised.get(REPORT, headers=OPS).json()["notes"] == "Cleaned the coil"


def test_notes_too_long_are_refused(authorised):
    reply = notes(authorised, 0, "x" * (sr.MAX_NOTES + 1))
    assert reply.status_code == 409 and reply.json()["code"] == "ILLEGAL_STATE"


@pytest.mark.parametrize("who,code", [(OTHER, 404), (MANAGER, 403), (OPS, 403)])
def test_only_the_assigned_technician_writes(authorised, who, code):
    assert notes(authorised, 0, who=who).status_code == code
    assert photo(authorised, who=who).status_code == code
    assert signoff(authorised, 0, who=who).status_code == code
    assert authorised.get(REPORT, headers=TECH).json()["notes"] == ""


def test_a_job_that_is_not_authorised_has_no_report_to_write(client):
    reply = notes(client, 0)
    assert reply.status_code == 409 and reply.json()["code"] == "ILLEGAL_STATE"


def test_an_unrelated_technician_cannot_read_the_report(authorised):
    assert authorised.get(REPORT, headers=OTHER).status_code == 404


# ---- photos ----------------------------------------------------------------------------------


def test_photo_is_stored_privately_and_served_by_a_signed_link(authorised):
    reply = photo(authorised, "before")
    assert reply.status_code == 200, reply.text
    store = authorised.app.state.photo_store
    assert len(store.objects) == 1
    shown = authorised.get(REPORT, headers=MANAGER).json()["photos"]
    assert shown[0]["kind"] == "before" and shown[0]["url"].startswith("memory://private/")
    assert "expires=" in shown[0]["url"]


def test_photo_row_records_hash_type_and_retention(authorised, engine):
    photo(authorised, "after", PNG)
    with engine.connect() as conn:
        row = conn.execute(select(report_photos)).mappings().one()
    assert row["content_type"] == "image/png" and row["size_bytes"] == len(PNG)
    assert len(row["sha256"]) == 64
    months = (row["retain_until"].year - row["created_at"].year) * 12 + (
        row["retain_until"].month - row["created_at"].month)
    assert months == 12


def test_photo_limits_per_kind_type_and_size(authorised):
    for _ in range(sr.MAX_PHOTOS_PER_KIND):
        assert photo(authorised, "before").status_code == 200
    over = photo(authorised, "before")
    assert over.status_code == 409 and "At most" in over.json()["message"]
    assert photo(authorised, "after").status_code == 200
    assert photo(authorised, "after", b"GIF89a....").status_code == 409
    assert photo(authorised, "after", b"<html>").status_code == 409
    assert photo(authorised, "after", JPEG + b"0" * sr.MAX_PHOTO_BYTES).status_code == 409
    assert photo(authorised, "sideways").status_code == 422
    assert len(authorised.app.state.photo_store.objects) == sr.MAX_PHOTOS_PER_KIND + 1


def test_a_header_cannot_pass_off_a_non_image(authorised):
    reply = authorised.post(f"{REPORT}/photos?kind=before", content=b"%PDF-1.4",
                            headers={**TECH, "Content-Type": "image/jpeg"})
    assert reply.status_code == 409


def test_no_photo_without_storage_and_a_store_failure_leaves_no_row(authorised, engine):
    authorised.app.state.photo_store.fail_put = True
    assert photo(authorised).status_code == 409
    with engine.connect() as conn:
        assert conn.execute(select(report_photos)).first() is None
    authorised.app.state.photo_store = None
    assert photo(authorised).status_code == 409


def test_purge_removes_only_photos_past_retention(authorised, engine):
    photo(authorised, "before")
    photo(authorised, "after", PNG)
    store = authorised.app.state.photo_store
    with engine.begin() as conn:
        first = conn.execute(select(report_photos.c.id).order_by(report_photos.c.created_at)
                             ).scalars().first()
        conn.execute(update(report_photos).where(report_photos.c.id == first).values(
            retain_until=datetime.now(UTC) - timedelta(days=1)))
    with engine.begin() as conn:
        assert wf.purge_expired(conn, store) == 1
    with engine.begin() as conn:
        assert wf.purge_expired(conn, store) == 0
    assert len(store.objects) == 1
    assert len(authorised.get(REPORT, headers=OPS).json()["photos"]) == 1


# ---- sign-off --------------------------------------------------------------------------------


def test_signoff_is_stored_as_data_and_does_not_touch_the_job(authorised, engine):
    with engine.connect() as conn:
        before = conn.execute(select(work_orders.c.status, work_orders.c.version).where(
            work_orders.c.id == "WO-4412")).one()
        drafts_before = conn.execute(select(drafts.c.id, drafts.c.version, drafts.c.status)
                                     .order_by(drafts.c.id)).all()
    reply = signoff(authorised, 0, kind="drawn", data=SIG)
    assert reply.status_code == 200 and reply.json()["replayed"] is False
    with engine.connect() as conn:
        after = conn.execute(select(work_orders.c.status, work_orders.c.version).where(
            work_orders.c.id == "WO-4412")).one()
        assert conn.execute(select(drafts.c.id, drafts.c.version, drafts.c.status)
                            .order_by(drafts.c.id)).all() == drafts_before
    assert tuple(after) == tuple(before)
    shown = authorised.get(REPORT, headers=MANAGER).json()["signoff"]
    assert shown["name"] == "Asha Rao" and shown["kind"] == "drawn" and shown["data"] == SIG
    assert shown["at"]


def test_signoff_needs_a_valid_name_and_signature(authorised):
    for kw in ({"name": "A"}, {"kind": "scribble"}, {"kind": "typed", "data": "Not Asha"},
               {"kind": "drawn", "data": "data:text/html;base64,PHA+"}, {"data": ""}):
        reply = signoff(authorised, 0, **kw)
        assert reply.status_code == 409, kw
    assert authorised.get(REPORT, headers=OPS).json()["signoff"] is None


def test_stale_signoff_is_refused(authorised):
    notes(authorised, 0)
    reply = signoff(authorised, 0)
    assert reply.status_code == 409 and reply.json()["code"] == "STALE_VERSION"
    assert reply.json()["current_version"] == 2


def test_signing_closes_the_report_and_a_replay_is_harmless(authorised):
    assert signoff(authorised, 0).status_code == 200
    again = signoff(authorised, 0)
    assert again.status_code == 200 and again.json()["replayed"] is True
    different = signoff(authorised, 0, name="Someone Else", data="Someone Else")
    assert different.status_code == 409 and different.json()["code"] == "ILLEGAL_STATE"
    version = authorised.get(REPORT, headers=TECH).json()["report_version"]
    assert notes(authorised, version).status_code == 409
    assert photo(authorised).status_code == 409


# ---- customer link ---------------------------------------------------------------------------


def test_ops_makes_a_link_and_the_customer_reads_it_without_login(authorised):
    notes(authorised, 0, "Replaced the filter")
    photo(authorised)
    signoff(authorised, 3)
    made = link(authorised)
    reply = public(authorised, made["token"])
    assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
    body = reply.json()
    assert body["work_order_id"] == "WO-4412" and body["notes"] == "Replaced the filter"
    assert body["signoff"]["name"] == "Asha Rao"
    assert body["photos"] and body["photos"][0]["url"]
    assert {e["kind"] for e in body["timeline"]} <= {
        "created", "scheduled", "visit_authorised", "completed", "invoice"}
    assert "visit_authorised" in {e["kind"] for e in body["timeline"]}


def test_the_customer_view_leaks_nothing_internal(authorised, engine):
    with engine.begin() as conn:
        conn.execute(update(work_orders).where(work_orders.c.id == "WO-4412").values(
            contact_phone="+91 98765 43210", contact_name="Ravi Contact"))
    notes(authorised, 0)
    reply = public(authorised, link(authorised)["token"])
    body_text = reply.text
    for entry in reply.json()["timeline"]:
        assert entry["note"] is None and entry["error"] is None
        assert entry["actor_name"] is None and entry["actor_role"] is None
    for hidden in ("98765", "Ravi Contact", "tech_cap", "300000", "T-17", "M-03", "O-01",
                   "last_error", "approval", "technician_id", "warehouse", "RF-410A",
                   "contact_phone", "credit_notes"):
        assert hidden not in body_text, hidden
    pdf = authorised.get(f"/v1/public/reports/{link(authorised)['token']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert b"98765" not in pdf.content and b"Ravi" not in pdf.content


def test_unknown_token_is_404_and_a_malformed_one_too(authorised):
    assert public(authorised, "nope").status_code == 404
    assert public(authorised, sr.new_token()).status_code == 404


def test_expired_link_stops_working(authorised, engine):
    made = link(authorised)
    assert public(authorised, made["token"]).status_code == 200
    with engine.begin() as conn:
        conn.execute(update(report_links).values(
            created_at=datetime.now(UTC) - timedelta(hours=3),
            expires_at=datetime.now(UTC) - timedelta(hours=1)))
    reply = public(authorised, made["token"])
    assert reply.status_code == 410 and reply.json()["code"] == "ILLEGAL_STATE"
    assert authorised.get(f"/v1/public/reports/{made['token']}/pdf").status_code == 410


def test_revoked_link_stops_working_at_once_and_other_links_stay(authorised):
    first, second = link(authorised), link(authorised)
    assert public(authorised, first["token"]).status_code == 200
    gone = authorised.post(f"/v1/admin/reports/WO-4412/links/{first['link_id']}/revoke",
                           headers=OPS)
    assert gone.status_code == 200 and gone.json()["replayed"] is False
    assert public(authorised, first["token"]).status_code == 410
    assert public(authorised, second["token"]).status_code == 200
    again = authorised.post(f"/v1/admin/reports/WO-4412/links/{first['link_id']}/revoke",
                            headers=OPS)
    assert again.json()["replayed"] is True


def test_only_ops_manages_links_and_the_token_is_stored_hashed(authorised, engine):
    for who in (TECH, MANAGER):
        assert authorised.post("/v1/admin/reports/WO-4412/links", json={}, headers=who
                               ).status_code == 403
        assert authorised.get("/v1/admin/reports/WO-4412/links", headers=who).status_code == 403
    made = link(authorised)
    with engine.connect() as conn:
        stored = conn.execute(select(report_links.c.token_hash)).scalar_one()
    assert stored == sr.hash_token(made["token"]) and made["token"] not in stored
    listed = authorised.get("/v1/admin/reports/WO-4412/links", headers=OPS).json()["links"]
    assert listed[0]["active"] is True and "token" not in repr(listed)


def test_link_duration_is_bounded_and_a_technician_cannot_revoke(authorised):
    for hours in (0, sr.MAX_LINK_HOURS + 1):
        assert authorised.post("/v1/admin/reports/WO-4412/links", json={"hours": hours},
                               headers=OPS).status_code == 409
    made = link(authorised)
    assert authorised.post(f"/v1/admin/reports/WO-4412/links/{made['link_id']}/revoke",
                           headers=TECH).status_code == 403
    assert public(authorised, made["token"]).status_code == 200


def test_a_link_for_one_job_never_shows_another(authorised):
    other = authorised.post("/v1/admin/reports/WO-9999/links", json={}, headers=OPS)
    assert other.status_code == 404


def test_actions_are_audited_without_content(authorised, engine):
    notes(authorised, 0, "private words")
    photo(authorised)
    signoff(authorised, 3)
    link(authorised)
    with engine.connect() as conn:
        rows = conn.execute(select(audit_log.c.action, audit_log.c.detail).where(
            audit_log.c.action.like("service_report.%"))).all()
    assert {r.action for r in rows} == {
        "service_report.notes", "service_report.photo", "service_report.signed",
        "service_report.link_created"}
    assert "private words" not in repr(rows) and "Asha" not in repr(rows)
