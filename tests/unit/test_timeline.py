"""Job timeline pure functions (change request 38): order, entries, role and customer filters."""
import json
from datetime import UTC, datetime, timedelta

import pytest

from services.core.domain import timeline as tl
from services.core.domain.timeline import Audience, EntryKind
from services.core.domain.vocab import Role

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
SECRET_NOTE = "Too expensive, use covered part"
SECRET_ERROR = "ERPNext 417: Item X cost 4500000 insufficient, token abc"


def at(minutes):
    return T0 + timedelta(minutes=minutes)


def raw(**over):
    base = {
        "work_order": {"id": "WO-1", "created_at": at(0), "created_by": "O-01",
                       "assigned_to": "T-17", "scheduled_from": at(30)},
        "users": {"O-01": {"name": "Asha", "role": "ops"},
                  "T-17": {"name": "Ravi", "role": "technician"},
                  "M-03": {"name": "Priya", "role": "manager"}},
        "drafts": [{"id": "d1", "kind": "authorise", "created_at": at(5)}],
        "approval_requests": [{"id": 1, "actor": "T-17", "at": at(6)}],
        "approvals": [{"id": "a1", "decision": "rejected", "manager_id": "M-03",
                       "decided_at": at(7), "note": SECRET_NOTE}],
        "confirmations": [{"id": "c1", "armed_at": at(8), "accepted_at": at(9), "method": "voice"}],
        "operations": [{"id": "OP-1", "kind": "authorise", "committed_at": at(9)}],
        "outbox": [
            {"event_id": "OP-1:authorise", "kind": "authorise", "status": "FAILED",
             "erp_ref": None, "last_error": SECRET_ERROR, "created_at": at(9), "synced_at": None},
            {"event_id": "OP-2:complete", "kind": "complete", "status": "SYNCED",
             "erp_ref": {"invoice": {"doctype": "Sales Invoice", "name": "SINV-7"},
                         "visit": {"doctype": "Maintenance Visit", "name": "MV-2"}},
             "last_error": None, "created_at": at(40), "synced_at": at(41)},
            {"event_id": "OP-3:pickup", "kind": "pickup", "status": "PENDING",
             "erp_ref": None, "last_error": None, "created_at": at(20), "synced_at": None}],
        "audit": [{"id": 5, "action": "work_order.details_edit", "actor": "O-01", "at": at(2),
                   "detail": {"fields": ["contact_phone", "symptom"]}},
                  {"id": 6, "action": "pickup.confirmed", "actor": "T-17", "at": at(19),
                   "detail": {"channel": "tap"}},
                  {"id": 7, "action": "erp.delivery_retry", "actor": "O-01", "at": at(15),
                   "detail": {}}],
    }
    base.update(over)
    return base


def entries(**over):
    return tl.build_entries(raw(**over))


def kinds(es):
    return [e.kind for e in es]


def test_entries_cover_every_source_and_order_oldest_first():
    es = tl.order(entries())
    assert [e.at for e in es] == sorted(e.at for e in es)
    assert set(kinds(es)) >= {
        EntryKind.CREATED, EntryKind.SCHEDULED, EntryKind.DETAILS_EDITED,
        EntryKind.DRAFT_PROPOSED, EntryKind.APPROVAL_REQUESTED, EntryKind.REJECTED,
        EntryKind.READ_BACK, EntryKind.CONFIRMED, EntryKind.VISIT_AUTHORISED,
        EntryKind.ERP_FAILED, EntryKind.ERP_RETRIED, EntryKind.ERP_PENDING, EntryKind.PICKUP,
        EntryKind.ERP_SYNCED, EntryKind.INVOICE}


def test_same_second_entries_use_the_kind_order_then_id():
    a = tl.TimelineEntry(id="b", at=T0, kind=EntryKind.CONFIRMED, summary="x")
    b = tl.TimelineEntry(id="a", at=T0, kind=EntryKind.READ_BACK, summary="x")
    c = tl.TimelineEntry(id="a", at=T0, kind=EntryKind.CREATED, summary="x")
    assert kinds(tl.order([a, b, c])) == [EntryKind.CREATED, EntryKind.READ_BACK,
                                          EntryKind.CONFIRMED]


def test_erp_documents_names_and_ignores_junk():
    ref = {"invoice": {"doctype": "Sales Invoice", "name": "S1"},
           "reservations": [{"doctype": "Stock Reservation Entry", "name": "R1"},
                            {"doctype": "Stock Reservation Entry", "name": "R1"}],
           "flag": True, "empty": {"doctype": "X"}}
    assert tl.erp_documents(ref) == ["Sales Invoice S1", "Stock Reservation Entry R1"]
    assert tl.erp_documents(None) == [] and tl.erp_documents("text") == []


def test_synced_complete_row_gives_an_invoice_entry_with_its_name():
    inv = [e for e in entries() if e.kind == EntryKind.INVOICE]
    assert [e.refs for e in inv] == [["SINV-7"]]


def test_a_failed_row_keeps_its_error_only_on_that_entry_and_cuts_it():
    long = "x" * 1000
    failed = [e for e in entries(outbox=[{
        "event_id": "e", "kind": "authorise", "status": "FAILED", "erp_ref": None,
        "last_error": long, "created_at": at(1), "synced_at": None}])
        if e.kind == EntryKind.ERP_FAILED]
    assert len(failed[0].error) == tl.MAX_ERROR


def test_superseded_rows_are_not_shown():
    es = entries(outbox=[{"event_id": "e", "kind": "authorise", "status": "SUPERSEDED",
                          "erp_ref": None, "last_error": None, "created_at": at(1),
                          "synced_at": None}])
    assert not [e for e in es if e.kind in (EntryKind.ERP_PENDING, EntryKind.ERP_SYNCED,
                                            EntryKind.ERP_FAILED)]


# ---- who sees what ----------------------------------------------------------------------

def view(audience, role):
    return tl.for_viewer(entries(), audience, role)


def dump(es):
    return json.dumps([e.model_dump(mode="json") for e in es])


def test_manager_sees_the_decision_name_and_note():
    rej = next(e for e in view(Audience.INTERNAL, Role.MANAGER) if e.kind == EntryKind.REJECTED)
    assert rej.actor_name == "Priya" and rej.note == SECRET_NOTE


def test_technician_sees_the_note_cr29_but_not_the_erp_error():
    es = view(Audience.INTERNAL, Role.TECHNICIAN)
    assert next(e for e in es if e.kind == EntryKind.REJECTED).note == SECRET_NOTE
    assert SECRET_ERROR not in dump(es)
    assert next(e for e in es if e.kind == EntryKind.ERP_FAILED).error is None


def test_ops_never_gets_a_manager_name_or_note_but_keeps_the_erp_error():
    es = view(Audience.INTERNAL, Role.OPS)
    rej = next(e for e in es if e.kind == EntryKind.REJECTED)
    assert rej.actor_name is None and rej.note is None and rej.actor_role == "manager"
    assert "Priya" not in dump(es) and SECRET_NOTE not in dump(es)
    assert next(e for e in es if e.kind == EntryKind.ERP_FAILED).error == SECRET_ERROR


def test_ops_still_sees_its_own_and_the_technician_names():
    es = view(Audience.INTERNAL, Role.OPS)
    assert next(e for e in es if e.kind == EntryKind.CREATED).actor_name == "Asha"
    assert next(e for e in es if e.kind == EntryKind.CONFIRMED).actor_name == "Ravi"


@pytest.mark.parametrize("role", list(Role))
def test_customer_view_is_milestones_only_with_fixed_wording(role):
    es = view(Audience.CUSTOMER, role)
    assert set(kinds(es)) <= tl.CUSTOMER_KINDS
    assert {e.summary for e in es} <= set(tl.CUSTOMER_TEXT.values())
    assert EntryKind.INVOICE in kinds(es) and EntryKind.CREATED in kinds(es)


# One test per forbidden field: the value is planted in every place it could travel.
FORBIDDEN = {
    "approval note": SECRET_NOTE,
    "erp error": SECRET_ERROR,
    "manager name": "Priya",
    "technician name": "Ravi",
    "ops name": "Asha",
    "contact phone": "+91 98765 43210",
    "technician cap": "5000000",
    "cost limit": "cap_paise",
    "internal reason": "Too expensive",
}


@pytest.mark.parametrize("field", FORBIDDEN)
def test_customer_view_never_carries(field):
    value = FORBIDDEN[field]
    planted = entries(
        approvals=[{"id": "a1", "decision": "rejected", "manager_id": "M-03",
                    "decided_at": at(7), "note": f"{SECRET_NOTE} {FORBIDDEN['contact phone']} "
                    f"{FORBIDDEN['technician cap']} cap_paise"}],
        audit=[{"id": 5, "action": "work_order.details_edit", "actor": "O-01", "at": at(2),
                "detail": {"fields": ["contact_phone"]}}])
    for e in planted:  # an internal entry that carries the value in every text field
        e.summary += f" {value}"
        e.error = (e.error or "") + value
        e.note = (e.note or "") + value
    out = dump(tl.for_viewer(planted, Audience.CUSTOMER, Role.OPS))
    assert value not in out


def test_customer_view_has_no_actor_note_error_or_refs_except_the_invoice_name():
    for e in view(Audience.CUSTOMER, Role.MANAGER):
        assert e.actor_name is None and e.actor_role is None
        assert e.note is None and e.error is None
        assert e.refs == (["SINV-7"] if e.kind == EntryKind.INVOICE else [])


def test_customer_view_drops_internal_kinds():
    es = view(Audience.CUSTOMER, Role.OPS)
    for kind in (EntryKind.REJECTED, EntryKind.ERP_FAILED, EntryKind.PICKUP,
                 EntryKind.DETAILS_EDITED, EntryKind.CONFIRMED, EntryKind.CREDIT_NOTE):
        assert kind not in kinds(es)


def test_no_entry_field_is_named_like_money_phone_or_cap():
    for name in tl.TimelineEntry.model_fields:
        assert not any(w in name for w in ("amount", "total", "paise", "phone", "cap"))
