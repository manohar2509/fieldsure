"""The job timeline (change request 38): one ordered, plain-language history of a work order.

Pure functions only. The repo reads rows, `build_entries` turns them into typed entries, and
`for_viewer` removes what the reader may not see. Nothing here imports a database.

Visibility rules (the filter is an allow-list, so a new field is hidden until it is listed):
  * customer audience: only business milestones, fixed wording, no names, notes, errors or refs
    other than the invoice name;
  * ops: internal entries, but never a manager's name or decision note (change requests 26, 29);
  * manager: everything internal;
  * technician (own job): internal entries with the manager's note (change request 29) but never
    the raw ERP error text.
No entry ever carries money, a contact phone or a technician cap.
"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from services.core.domain.contracts import Model
from services.core.domain.vocab import DraftKind, OutboxKind, OutboxStatus, Role

MAX_ERROR = 300
DEFAULT_LIMIT = 100
MAX_LIMIT = 200


class Audience(StrEnum):
    INTERNAL = "internal"
    CUSTOMER = "customer"


class EntryKind(StrEnum):
    """Declaration order is the tie-break when two entries share one timestamp."""

    CREATED = "created"
    SCHEDULED = "scheduled"
    DETAILS_EDITED = "details_edited"
    DRAFT_PROPOSED = "draft_proposed"
    APPROVAL_REQUESTED = "approval_requested"
    APPROVED = "approved"
    REJECTED = "rejected"
    READ_BACK = "read_back"
    CONFIRMED = "confirmed"
    VISIT_AUTHORISED = "visit_authorised"
    PICKUP = "pickup"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    CREDIT_NOTE = "credit_note"
    ERP_PENDING = "erp_pending"
    ERP_SYNCED = "erp_synced"
    ERP_FAILED = "erp_failed"
    ERP_RETRIED = "erp_retried"
    INVOICE = "invoice"


_RANK = {kind: i for i, kind in enumerate(EntryKind)}

# The business milestones a customer may see, with the only wording they get.
CUSTOMER_TEXT = {
    EntryKind.CREATED: "Your service request was logged",
    EntryKind.SCHEDULED: "A visit was scheduled",
    EntryKind.VISIT_AUTHORISED: "The visit was authorised and started",
    EntryKind.COMPLETED: "The work was completed",
    EntryKind.INVOICE: "An invoice was issued",
}
CUSTOMER_KINDS = frozenset(CUSTOMER_TEXT)


class TimelineEntry(Model):
    id: str
    at: datetime
    kind: EntryKind
    summary: str
    actor_role: str | None = None   # technician, manager, ops, system
    actor_name: str | None = None
    note: str | None = None         # the manager's decision note, on approved and rejected only
    error: str | None = None        # cut ERP error text, on erp_failed only
    refs: list[str] = []            # receipt id, ERP document names, invoice name


class JobTimeline(Model):
    work_order_id: str
    audience: Audience
    entries: list[TimelineEntry]
    truncated: bool = False


def order(entries: list[TimelineEntry]) -> list[TimelineEntry]:
    """Oldest first; one timestamp is broken by the kind order, then by the stable id."""
    return sorted(entries, key=lambda e: (e.at, _RANK[e.kind], e.id))


def customer_safe(entries: list[TimelineEntry]) -> list[TimelineEntry]:
    """Rebuild each milestone from nothing but its time, kind and (for an invoice) its name.

    Built by allow-list: the internal summary, actor, note, error and refs are never copied.
    """
    out = []
    for e in entries:
        if e.kind not in CUSTOMER_KINDS:
            continue
        refs = e.refs[:1] if e.kind == EntryKind.INVOICE else []
        out.append(TimelineEntry(id=e.id, at=e.at, kind=e.kind, summary=CUSTOMER_TEXT[e.kind],
                                 refs=refs))
    return out


def internal_for(entries: list[TimelineEntry], role: Role) -> list[TimelineEntry]:
    out = []
    for e in entries:
        data = e.model_copy()
        if role == Role.OPS and e.actor_role == Role.MANAGER:
            data.actor_name = None
            data.note = None
        if role == Role.TECHNICIAN:
            data.error = None
        out.append(data)
    return out


def for_viewer(entries: list[TimelineEntry], audience: Audience, role: Role) -> list[TimelineEntry]:
    ordered = order(entries)
    return customer_safe(ordered) if audience == Audience.CUSTOMER else internal_for(ordered, role)


def erp_documents(erp_ref: Any) -> list[str]:
    """ERP document names such as 'Sales Invoice ACC-SINV-1', in a fixed order, no duplicates."""
    if not isinstance(erp_ref, dict):
        return []
    found: list[str] = []
    for key in sorted(erp_ref):
        value = erp_ref[key]
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and item.get("doctype") and item.get("name"):
                label = f"{item['doctype']} {item['name']}"
                if label not in found:
                    found.append(label)
    return found


def _invoice_name(erp_ref: Any) -> str | None:
    invoice = erp_ref.get("invoice") if isinstance(erp_ref, dict) else None
    if isinstance(invoice, dict) and invoice.get("name"):
        return str(invoice["name"])
    return None


_PROPOSED = {
    DraftKind.AUTHORISE: "Repair request prepared",
    DraftKind.COMPLETE: "Completion prepared",
    DraftKind.CANCEL: "Cancellation prepared",
    DraftKind.CREDIT_NOTE: "Credit note prepared",
}
_COMMITTED = {
    DraftKind.AUTHORISE: (EntryKind.VISIT_AUTHORISED, "Saved. The repair is authorised"),
    DraftKind.COMPLETE: (EntryKind.COMPLETED, "Saved. The repair is marked complete"),
    DraftKind.CANCEL: (EntryKind.CANCELLED, "Saved. The parts were cancelled"),
    DraftKind.CREDIT_NOTE: (EntryKind.CREDIT_NOTE, "Saved. The credit note was issued"),
}
_ERP_STEP = {
    DraftKind.AUTHORISE: "reservation", DraftKind.COMPLETE: "completion",
    DraftKind.CANCEL: "cancellation", DraftKind.CREDIT_NOTE: "credit note",
    OutboxKind.PICKUP: "depot pick-up",
}


def _cut(text: str | None) -> str | None:
    return None if not text else text[:MAX_ERROR]


def build_entries(raw: dict[str, Any]) -> list[TimelineEntry]:
    """Turn the repo's rows into entries. `raw` keys: work_order, users (id to name and role),
    drafts, approval_requests, approvals, confirmations, operations, outbox, audit."""
    wo = raw["work_order"]
    users = raw["users"]
    wid = wo["id"]

    def person(user_id: str | None) -> tuple[str | None, str | None]:
        u = users.get(user_id) if user_id else None
        return (u["role"], u["name"]) if u else (None, None)

    out: list[TimelineEntry] = []

    def add(eid: str, at: datetime, kind: EntryKind, summary: str, *, user_id: str | None = None,
            role: str | None = None, **extra: Any) -> None:
        r, name = person(user_id)
        out.append(TimelineEntry(id=eid, at=at, kind=kind, summary=summary,
                                 actor_role=r or role, actor_name=name, **extra))

    add(f"wo:{wid}", wo["created_at"], EntryKind.CREATED, "Job created",
        user_id=wo["created_by"], role="ops")
    if wo.get("scheduled_from"):
        add(f"sched:{wid}", wo["scheduled_from"], EntryKind.SCHEDULED, "Visit window starts",
            role="system")

    tech = wo.get("assigned_to")
    for d in raw["drafts"]:
        add(f"draft:{d['id']}", d["created_at"], EntryKind.DRAFT_PROPOSED,
            _PROPOSED.get(d["kind"], "Request prepared"), user_id=tech, role="technician")
    for a in raw["approval_requests"]:
        add(f"areq:{a['id']}", a["at"], EntryKind.APPROVAL_REQUESTED,
            "Asked a manager to approve", user_id=a["actor"], role="technician")
    for p in raw["approvals"]:
        approved = p["decision"] == "approved"
        add(f"appr:{p['id']}", p["decided_at"],
            EntryKind.APPROVED if approved else EntryKind.REJECTED,
            "Approved the request" if approved else "Said no to the request",
            user_id=p["manager_id"], role="manager", note=p["note"])
    for c in raw["confirmations"]:
        if c["armed_at"]:
            add(f"read:{c['id']}", c["armed_at"], EntryKind.READ_BACK,
                "The request was read back", role="system")
        if c["accepted_at"]:
            how = "by tap" if c["method"] == "tap" else "by voice"
            add(f"conf:{c['id']}", c["accepted_at"], EntryKind.CONFIRMED,
                f"Confirmed {how}", user_id=tech, role="technician")
    for o in raw["operations"]:
        kind, text = _COMMITTED.get(o["kind"], (EntryKind.VISIT_AUTHORISED, "Saved"))
        add(f"op:{o['id']}", o["committed_at"], kind, text, user_id=tech, role="technician",
            refs=[f"Receipt {o['id']}"])
    for r in raw["outbox"]:
        step = _ERP_STEP.get(r["kind"], "step")
        eid = f"erp:{r['event_id']}"
        docs = erp_documents(r["erp_ref"])
        if r["status"] == OutboxStatus.SYNCED and r["synced_at"]:
            add(eid, r["synced_at"], EntryKind.ERP_SYNCED, f"The ERP recorded the {step}",
                role="system", refs=docs)
            invoice = _invoice_name(r["erp_ref"])
            if invoice:
                add(f"inv:{r['event_id']}", r["synced_at"], EntryKind.INVOICE,
                    "Invoice issued", role="system", refs=[invoice])
        elif r["status"] == OutboxStatus.FAILED:
            add(eid, r["created_at"], EntryKind.ERP_FAILED,
                f"The ERP did not accept the {step}. Ops can retry it",
                role="system", error=_cut(r["last_error"]))
        elif r["status"] == OutboxStatus.PENDING:
            add(eid, r["created_at"], EntryKind.ERP_PENDING,
                f"Waiting to send the {step} to the ERP", role="system")
    for a in raw["audit"]:
        if a["action"] == "work_order.details_edit":
            fields = ", ".join(str(f).replace("_", " ") for f in a["detail"].get("fields", []))
            add(f"aud:{a['id']}", a["at"], EntryKind.DETAILS_EDITED,
                f"Job details edited: {fields}" if fields else "Job details edited",
                user_id=a["actor"], role="ops")
        elif a["action"] == "pickup.confirmed":
            how = "by voice" if a["detail"].get("channel") == "voice" else "by tap"
            add(f"aud:{a['id']}", a["at"], EntryKind.PICKUP,
                f"Parts collected from the depot {how}", user_id=a["actor"], role="technician")
        elif a["action"] == "erp.delivery_retry":
            add(f"aud:{a['id']}", a["at"], EntryKind.ERP_RETRIED,
                "Ops asked the ERP delivery to try again", user_id=a["actor"], role="ops")
    return out
