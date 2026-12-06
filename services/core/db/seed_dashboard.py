"""A believable month of synthetic history on top of the demo fixture, so dashboards are not empty.

`seed.reset()` stays small because tests and the hero script depend on its ids and stock. This
module adds rows after it: more people, clients, parts, about thirty work orders in every state,
approvals, repeat repairs, cancellations, ERP rows, voice sessions, reply times and turns.

It is deterministic (fixed random seed, all times relative to the database clock) and idempotent
(`load` does nothing when its marker work order exists; `reset_demo` empties first). History rows
are written directly with timestamps in the past, because the real workflows stamp "now".
Everything is fictional; names end with "(demo)" and phones are not real numbers.

Run as `python -m services.core.db.seed` (that is `make reset-demo` and `make seed-staging`).
"""
from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import Connection, func, insert, select

from services.core.db import seed
from services.core.db import tables as t
from services.core.domain.contracts import (
    CancellationMetadata,
    CancellationSelection,
    DraftBody,
    DraftLine,
    Receipt,
    canonical_hash,
)
from services.core.domain.vocab import (
    ApprovalDecision,
    DraftKind,
    DraftStatus,
    OutboxStatus,
    Role,
    UserStatus,
    WorkOrderStatus,
)

MARKER_WORK_ORDER = "WO-4501"
ORG = "ORG-DEFAULT"
MIN = timedelta(minutes=1)

# (id, name, role, status, language, phone digits, last sign-in hours ago)
PEOPLE = [
    ("M-04", "Anil", Role.MANAGER, UserStatus.ACTIVE, "en", "04", 3),
    ("T-31", "Asha", Role.TECHNICIAN, UserStatus.ACTIVE, "hi-en", "31", 5),
    ("T-33", "Imran", Role.TECHNICIAN, UserStatus.ACTIVE, "hi-en", "33", 26),
    ("T-35", "Kiran", Role.TECHNICIAN, UserStatus.ACTIVE, "te-en", "35", 30),
    ("T-37", "Meera", Role.TECHNICIAN, UserStatus.ACTIVE, "te-en", "37", 50),
    ("T-40", "Vikram", Role.TECHNICIAN, UserStatus.DISABLED, "hi-en", "40", 400),
    ("O-02", "Ops Lead", Role.OPS, UserStatus.ACTIVE, "en", "02", 8),
    ("O-03", "Ops Trainee", Role.OPS, UserStatus.INVITED, "en", "03", None),
]
# technician -> (manager, van, depot, territory, cap)
TECHNICIANS = {
    "T-31": ("M-03", "V-31", "DEPOT-MADHAPUR", "Kondapur"),
    "T-33": ("M-04", "V-33", "DEPOT-SECUNDERABAD", "Secunderabad"),
    "T-35": ("M-04", "V-35", "DEPOT-SECUNDERABAD", "Uppal"),
    "T-37": ("M-04", "V-37", "DEPOT-SECUNDERABAD", "Alwal"),
    "T-40": ("M-03", None, "DEPOT-MADHAPUR", "Kukatpally"),
}
MANAGER_OF = {"T-17": "M-03", "T-22": "M-03", "T-31": "M-03",
              "T-33": "M-04", "T-35": "M-04", "T-37": "M-04"}

CLIENTS = [("CL-02", "Orion Data Centre (demo)", 2500000),
           ("CL-03", "Lakeview Mall (demo)", 500000)]
CONTRACTS = [("C8", "CL-02"), ("C9", "CL-03")]
COVERAGE = [  # C9 has no row for FM-01 and RF-32, so coverage there is unknown
    ("C8", "EV-01", True), ("C8", "CT-01", True), ("C8", "FM-01", True), ("C8", "FD-01", True),
    ("C8", "RF-32", False), ("C9", "CT-01", True), ("C9", "FD-01", True)]
PARTS = [("CT-01", "Compressor contactor", "pc", 85000, 4),
         ("FM-01", "Fan motor", "pc", 280000, 3),
         ("FD-01", "Filter drier", "pc", 45000, 6),
         ("RF-32", "R32 refrigerant gas", "g", 300, 5000)]
WAREHOUSES = [("V-31", "Van 31", "van"), ("V-33", "Van 33", "van"), ("V-35", "Van 35", "van"),
              ("V-37", "Van 37", "van"),
              ("DEPOT-SECUNDERABAD", "Secunderabad depot", "depot")]
# (warehouse, part, on hand). Two rows at zero and two below the largest request.
STOCK = [("V-31", "CT-01", 4), ("V-31", "FM-01", 0), ("V-31", "RF-32", 5000),
         ("V-33", "FD-01", 6), ("V-33", "RF-32", 5000), ("V-33", "CT-01", 0),
         ("V-35", "FD-01", 6), ("V-35", "FM-01", 3), ("V-37", "CT-01", 4),
         ("DEPOT-SECUNDERABAD", "FM-01", 2), ("DEPOT-SECUNDERABAD", "CT-01", 4),
         ("DEPOT-SECUNDERABAD", "FD-01", 3), ("DEPOT-SECUNDERABAD", "RF-32", 5000),
         ("DEPOT-MADHAPUR", "FM-01", 2)]
UNITS = [("DC-01", "CL-02", "C8"), ("DC-02", "CL-02", "C8"), ("DC-03", "CL-02", "C8"),
         ("LM-01", "CL-03", "C9"), ("LM-02", "CL-03", "C9"), ("LM-03", "CL-03", "C9")]
FITTED = ("CT-01", "FM-01", "FD-01", "RF-32", "EV-01")
VAN = {"T-17": "V-17", "T-22": "DEPOT-MADHAPUR", "T-31": "V-31", "T-33": "V-33",
       "T-35": "V-35", "T-37": "V-37"}
CONTRACT_OF = {"VRF-02": "C7", "VRF-05": "C7", **{s: c for s, _, c in UNITS}}
CLIENT_OF = {"VRF-02": "CL-01", "VRF-05": "CL-01", **{s: c for s, c, _ in UNITS}}

Line = tuple[str, int]  # part id, quantity


# Synthetic job detail (CR36), rotated over the demo jobs.
SYMPTOMS = [
    ("Unit not cooling, compressor starts then stops", "Main plant room"),
    ("Water leaking from the indoor unit drain pan", "Second floor ward"),
    ("Error code on the controller, fan runs but no cold air", "Server room"),
    ("Loud vibration from the outdoor unit at start-up", "Roof plant deck"),
]


@dataclass(frozen=True)
class Job:
    wo: str
    serial: str
    tech: str
    status: WorkOrderStatus
    lines: tuple[Line, ...]
    days: float          # authorisation committed this many days ago
    wait_min: float      # minutes between the request and the decision
    superseded: bool = False   # approved once, then corrected and approved again
    cancelled_days: float | None = None   # cancelled this many days ago
    partial: tuple[int, int] | None = None  # (days ago, grams or pieces released)


COMMITTED = [
    Job("WO-4521", "DC-01", "T-33", WorkOrderStatus.AUTHORISED, (("CT-01", 1),), 0.1, 4),
    Job("WO-4522", "LM-01", "T-31", WorkOrderStatus.AUTHORISED, (("FM-01", 1),), 0.3, 3),
    Job("WO-4523", "DC-03", "T-35", WorkOrderStatus.AUTHORISED, (("RF-32", 2500),), 1.5, 9),
    Job("WO-4524", "LM-02", "T-22", WorkOrderStatus.AUTHORISED, (("FD-01", 2),), 2.0, 4),
    Job("WO-4525", "DC-02", "T-37", WorkOrderStatus.AUTHORISED, (("EV-01", 1),), 3.2, 5, True),
    Job("WO-4526", "VRF-05", "T-17", WorkOrderStatus.AUTHORISED, (("RF-410A", 1500),), 4.0, 3,
        partial=(2, 500)),
    Job("WO-4527", "LM-03", "T-31", WorkOrderStatus.COMPLETION_REVIEW, (("CT-01", 2),), 5.0, 2),
    Job("WO-4528", "DC-01", "T-33", WorkOrderStatus.COMPLETION_REVIEW, (("RF-32", 1200),), 6.0, 7),
    Job("WO-4531", "DC-02", "T-33", WorkOrderStatus.COMPLETED, (("EV-01", 1),), 51, 4),
    Job("WO-4532", "DC-02", "T-35", WorkOrderStatus.COMPLETED, (("EV-01", 1),), 70, 6),
    Job("WO-4533", "LM-01", "T-31", WorkOrderStatus.COMPLETED, (("FD-01", 1),), 33, 3),
    Job("WO-4534", "LM-01", "T-22", WorkOrderStatus.COMPLETED, (("FD-01", 1),), 12, 5),
    Job("WO-4535", "VRF-05", "T-17", WorkOrderStatus.COMPLETED, (("PT-S", 1),), 9, 4),
    Job("WO-4536", "DC-03", "T-37", WorkOrderStatus.COMPLETED, (("FM-01", 1),), 15, 12, True),
    Job("WO-4537", "LM-02", "T-31", WorkOrderStatus.COMPLETED, (("CT-01", 1),), 20, 2),
    Job("WO-4538", "DC-01", "T-35", WorkOrderStatus.COMPLETED, (("FD-01", 3),), 26, 6),
    Job("WO-4541", "DC-03", "T-33", WorkOrderStatus.CANCELLED, (("FM-01", 1),), 6, 5,
        cancelled_days=3),
    Job("WO-4542", "LM-03", "T-22", WorkOrderStatus.CANCELLED, (("FM-01", 1),), 9, 8,
        cancelled_days=5),
]

# Waiting for a decision: (wo, serial, tech, lines, minutes ago it was requested)
WAITING = [
    ("WO-4510", "DC-02", "T-31", (("RF-32", 4000), ("EV-01", 1)), 14),   # repeat and over limit
    ("WO-4511", "LM-01", "T-22", (("FM-01", 1),), 6),
    ("WO-4512", "LM-02", "T-31", (("CT-01", 1), ("RF-32", 1000)), 1),
    ("WO-4513", "DC-01", "T-33", (("RF-32", 3000),), 3),
    ("WO-4514", "LM-03", "T-35", (("FM-01", 1),), 9),
]
# Drafting, with one earlier version the manager said no to: (wo, serial, tech, note)
REJECTED = [("WO-4507", "DC-01", "T-33", "Use depot stock", 2.0),
            ("WO-4508", "LM-03", "T-22", "Over budget", 5.0),
            ("WO-4501", "LM-02", "T-31", "Need to see the job", 1.5)]
OPEN_ASSIGNED = [("WO-4501", "LM-02", "T-31"), ("WO-4502", "DC-02", "T-35"),
                 ("WO-4503", "DC-01", "T-22"), ("WO-4507", "DC-01", "T-33"),
                 ("WO-4508", "LM-03", "T-22")]
POOL = [("WO-4504", "LM-01", 26 * MIN), ("WO-4505", "DC-03", timedelta(hours=3)),
        ("WO-4506", "VRF-02", timedelta(days=1))]

SPOKEN = {
    "en": [("user", "The fan motor on unit {u} is burnt out. I need a new one."),
           ("model", "Fan motor, one piece. Which stock should I use?"),
           ("user", "Take it from the van."), ("model", "Done. I will ask the manager.")],
    "hi-en": [("user", "{u} ka contactor kharab hai, ek naya chahiye."),
              ("model", "Contactor, ek piece. Van se loon?"),
              ("user", "Ruko, valve theek hai, sirf sensor."),
              ("model", "Samajh gaya. Sirf sensor, ek piece.")],
    "te-en": [("user", "{u} lo filter drier marchali, okati kavali."),
              ("model", "Filter drier, one piece. Depot nundi teesukovala?"),
              ("user", "Avunu, depot nundi."), ("model", "Sare. Manager ki pampistanu.")],
}


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def ago(self, **kw: float) -> datetime:
        return self.now - timedelta(**kw)


def _price(prices: dict[str, int], part: str, qty: int) -> int:
    return prices[part] * qty


def _line(part: str, qty: int, warehouse: str, contract: str, covered: dict[tuple[str, str], bool],
          prices: dict[str, int]) -> DraftLine:
    state = covered.get((contract, part))
    coverage: Literal["covered", "excluded", "unknown"] = (
        "unknown" if state is None else "covered" if state else "excluded")
    billable = coverage != "covered"
    return DraftLine(part_id=part, qty=qty, warehouse_id=warehouse, billable=billable,
                     coverage=coverage, rate_paise=prices[part],
                     amount_paise=_price(prices, part, qty) if billable else 0)


def load(conn: Connection) -> bool:
    """Add the history. Returns False, changing nothing, when it is already there."""
    if conn.execute(select(t.work_orders.c.id).where(
            t.work_orders.c.id == MARKER_WORK_ORDER)).first():
        return False
    rng = random.Random(20261205)
    clock = _Clock(conn.execute(select(func.now())).scalar_one())
    _people_and_stock(conn, clock)
    prices = {str(p): int(v) for p, v in conn.execute(
        select(t.parts.c.id, t.parts.c.unit_price_paise))}
    covered = {(str(c), str(p)): bool(v) for c, p, v in conn.execute(
        select(t.contract_coverage.c.contract_id, t.contract_coverage.c.part_id,
               t.contract_coverage.c.covered))}
    ctx = _Ctx(conn, clock, rng, prices, covered)
    ctx.work_orders()
    for job in COMMITTED:
        ctx.committed(job)
    ctx.waiting_and_open()
    ctx.sessions_and_latency()
    ctx.turns_and_actions()
    ctx.flush_outbox()
    return True


def reset_demo(conn: Connection) -> None:
    """The small fixture, then the history. What `python -m services.core.db.seed` runs."""
    seed.reset(conn)
    load(conn)


def _people_and_stock(conn: Connection, clock: _Clock) -> None:
    for uid, name, role, status, lang, digits, hours in PEOPLE:
        conn.execute(insert(t.users).values(
            id=uid, org_id=ORG, email=f"{name.lower().replace(' ', '.')}@coolserv.demo",
            name=name, phone=f"+91 00000 000{digits}", role=role.value, status=status.value,
            language=lang, last_login_at=None if hours is None else clock.ago(hours=hours)))
    conn.execute(insert(t.manager_profiles).values(
        user_id="M-04", approval_limit_paise=2000000, region="Secunderabad", notify_email=True))
    conn.execute(insert(t.warehouses), [{"id": i, "name": n, "kind": k} for i, n, k in WAREHOUSES])
    for tech, (manager, van, depot, territory) in TECHNICIANS.items():
        conn.execute(insert(t.technician_profiles).values(
            user_id=tech, manager_id=manager, van_warehouse_id=van, depot_warehouse_id=depot,
            preferred_language=next(p[4] for p in PEOPLE if p[0] == tech),
            default_tech_cap_paise=300000, employee_code=f"EMP-{tech[2:]}", territory=territory))
    conn.execute(insert(t.clients), [{"id": i, "name": n, "preapproval_cap_paise": c}
                                     for i, n, c in CLIENTS])
    conn.execute(insert(t.contracts), [
        {"id": c, "client_id": cl, "valid_from": clock.now.date() - timedelta(days=400),
         "valid_to": clock.now.date() + timedelta(days=330)} for c, cl in CONTRACTS])
    conn.execute(insert(t.contract_coverage), [
        {"contract_id": c, "part_id": p, "covered": v} for c, p, v in COVERAGE])
    conn.execute(insert(t.parts), [
        {"id": i, "name": n, "unit": u, "unit_price_paise": p, "min_qty": 1, "max_qty": m}
        for i, n, u, p, m in PARTS])
    conn.execute(insert(t.equipment), [
        {"serial_no": s, "client_id": c, "contract_id": k, "model": "Precision cooling unit"}
        for s, c, k in UNITS])
    conn.execute(insert(t.equipment_parts), [
        {"serial_no": s, "part_id": p} for s, _, _ in UNITS for p in FITTED])
    conn.execute(insert(t.inventory), [
        {"warehouse_id": w, "part_id": p, "on_hand": n, "reserved": 0} for w, p, n in STOCK])


class _Ctx:
    def __init__(self, conn: Connection, clock: _Clock, rng: random.Random,
                 prices: dict[str, int], covered: dict[tuple[str, str], bool]) -> None:
        self.conn, self.clock, self.rng = conn, clock, rng
        self.prices, self.covered = prices, covered
        self.outbox_rows: list[dict[str, Any]] = []
        self.seq: dict[str, int] = {}

    # ---- helpers ---------------------------------------------------------
    def audit(self, at: datetime, corr: str, actor: str, action: str, detail: dict) -> None:
        self.conn.execute(insert(t.audit_log).values(
            correlation_id=corr, actor=actor, action=action, detail=detail, at=at))

    def body(self, wo: str, serial: str, tech: str, lines: tuple[Line, ...]) -> DraftBody:
        contract = CONTRACT_OF[serial]
        return DraftBody(work_order_id=wo, contract_id=contract, lines=[
            _line(p, q, VAN[tech], contract, self.covered, self.prices) for p, q in lines])

    def draft(self, body: DraftBody, status: DraftStatus, version: int, at: datetime,
              kind: DraftKind = DraftKind.AUTHORISE, bodies: list[DraftBody] | None = None) -> str:
        draft_id = str(uuid.UUID(int=self.rng.getrandbits(128), version=4))
        self.conn.execute(insert(t.drafts).values(
            id=draft_id, work_order_id=body.work_order_id, kind=kind.value, version=version,
            status=status.value, canonical_hash=canonical_hash(body),
            body=body.model_dump(mode="json"), created_at=at))
        for number, version_body in enumerate(bodies or [body], start=1):
            self.conn.execute(insert(t.draft_versions).values(
                draft_id=draft_id, version=number, canonical_hash=canonical_hash(version_body),
                body=version_body.model_dump(mode="json"), created_at=at))
        return draft_id

    def decide(self, draft_id: str, version: int, body: DraftBody, manager: str, at: datetime,
               wait_min: float, decision: ApprovalDecision, note: str, tech: str,
               superseded: bool = False) -> None:
        digest = canonical_hash(body)
        requested = at - timedelta(minutes=wait_min)
        self.audit(requested, draft_id, tech, "approval.requested",
                   {"draft_id": draft_id, "version": version, "hash": digest})
        self.conn.execute(insert(t.approvals).values(
            draft_id=draft_id, version=version, canonical_hash=digest, manager_id=manager,
            decision=decision.value, superseded=superseded, decided_at=at))
        self.audit(at, draft_id, manager, "approval.decided",
                   {"decision": decision.value, "reason": note, "manager_id": manager,
                    "hash": digest})

    def next_seq(self, wo: str) -> int:
        self.seq[wo] = self.seq.get(wo, 0) + 1
        return self.seq[wo]

    def queue_erp(self, **row: Any) -> None:
        self.outbox_rows.append(row)

    # ---- rows ------------------------------------------------------------
    def work_orders(self) -> None:
        rows = []
        for job in COMMITTED:
            created = self.clock.ago(days=job.days + 0.1)
            rows.append(self._wo(job.wo, job.serial, job.tech, job.status.value, created))
        for wo, serial, tech, _, minutes in WAITING:
            rows.append(self._wo(wo, serial, tech, "open", self.clock.ago(minutes=minutes + 40)))
        rows.append(self._wo("WO-4515", "DC-03", "T-37", "open", self.clock.ago(hours=2)))
        for wo, serial, tech in OPEN_ASSIGNED:
            rows.append(self._wo(wo, serial, tech, "open", self.clock.ago(days=2.5)))
        for wo, serial, age in POOL:
            rows.append(self._wo(wo, serial, None, "open", self.clock.now - age))
        self.conn.execute(insert(t.work_orders), rows)

    def _wo(self, wo: str, serial: str, tech: str | None, status: str,
            created: datetime) -> dict[str, Any]:
        symptom, site = SYMPTOMS[int(wo.split("-")[1]) % len(SYMPTOMS)]
        return {"id": wo, "client_id": CLIENT_OF[serial], "serial_no": serial,
                "assigned_to": tech, "status": status, "tech_cap_paise": 300000,
                "created_at": created, "created_by": "O-01",
                "symptom": symptom, "site_name": site, "contact_name": "Site desk",
                "contact_phone": "+91 555 010 0100"}

    def committed(self, job: Job) -> None:
        manager = MANAGER_OF[job.tech]
        committed_at = self.clock.ago(days=job.days)
        decided_at = committed_at - 3 * MIN
        final = self.body(job.wo, job.serial, job.tech, job.lines)
        bodies = [final]
        if job.superseded:
            first = self.body(job.wo, job.serial, job.tech,
                              tuple((p, q + 1 if p != "EV-01" else q) for p, q in job.lines))
            bodies = [first, final]
        draft_id = self.draft(final, DraftStatus.COMMITTED, len(bodies),
                              decided_at - timedelta(minutes=job.wait_min + 4), bodies=bodies)
        if job.superseded:
            self.decide(draft_id, 1, bodies[0], manager,
                        decided_at - timedelta(minutes=job.wait_min + 6), 3,
                        ApprovalDecision.APPROVED, "Approved", job.tech, superseded=True)
        self.decide(draft_id, len(bodies), final, manager, decided_at, job.wait_min,
                    ApprovalDecision.APPROVED, self.rng.choice(
                        ["Approved", "OK, go ahead", "Fine. Keep the old part for me."]),
                    job.tech)
        op_id = f"OP-{job.wo}"
        total = sum(line.amount_paise for line in final.lines)
        receipt = Receipt(operation_id=op_id, kind="authorise", version=len(bodies),
                          total_paise=total, lines=final.lines, erp_status="SYNCED")
        self.conn.execute(insert(t.operations).values(
            id=op_id, draft_id=draft_id, version=len(bodies), kind="authorise",
            receipt=receipt.model_dump(mode="json"), committed_at=committed_at))
        self.conn.execute(insert(t.operation_lines), [
            {"operation_id": op_id, "line_no": n, "part_id": line.part_id,
             "warehouse_id": line.warehouse_id, "qty": line.qty,
             "unit_price_paise": line.rate_paise, "billable": line.billable}
            for n, line in enumerate(final.lines, start=1)])
        self.queue_erp(wo=job.wo, kind="authorise", at=committed_at,
                    state=OutboxStatus.SYNCED)
        if job.status == WorkOrderStatus.COMPLETED:
            self.queue_erp(wo=job.wo, kind="complete", at=committed_at + timedelta(hours=3),
                           state=OutboxStatus.SYNCED)
            self.queue_erp(wo=job.wo, kind="report", at=committed_at + timedelta(hours=4),
                           state=OutboxStatus.SYNCED)
        if job.cancelled_days is not None:
            self.cancel(job, draft_id, op_id, total, manager)
        elif job.partial is not None:
            self.cancel(job, draft_id, op_id, total, manager, partial=job.partial)

    def cancel(self, job: Job, original_draft: str, original_op: str, total: int, manager: str,
               partial: tuple[int, int] | None = None) -> None:
        days = job.cancelled_days if partial is None else float(partial[0])
        assert days is not None
        at = self.clock.ago(days=days)
        part, qty = job.lines[0]
        released_qty = qty if partial is None else partial[1]
        released = total if partial is None else self.prices[part] * released_qty
        remaining = total - released
        meta = CancellationMetadata(
            original_operation_id=original_op, expected_work_order_version=1,
            selections=[CancellationSelection(original_line_no=1, reservation_id=f"RS-{job.wo}",
                                              qty=released_qty)],
            remaining_total_paise=remaining)
        body = DraftBody(work_order_id=job.wo, kind="cancel", cancellation=meta, lines=[])
        draft_id = self.draft(body, DraftStatus.COMMITTED, 1, at - 2 * MIN, kind=DraftKind.CANCEL)
        op_id = f"OPC-{job.wo}"
        receipt = Receipt(operation_id=op_id, kind="cancel", version=1, total_paise=released,
                          lines=[], erp_status="SYNCED", original_operation_id=original_op,
                          released_paise=released, remaining_total_paise=remaining)
        self.conn.execute(insert(t.operations).values(
            id=op_id, draft_id=draft_id, version=1, kind="cancel",
            receipt=receipt.model_dump(mode="json"), committed_at=at))
        self.conn.execute(insert(t.cancellation_fyis).values(
            operation_id=op_id, original_operation_id=original_op, work_order_id=job.wo,
            reason="CUSTOMER_DECLINED", released_paise=released, remaining_total_paise=remaining,
            original_manager_id=manager, committed_at=at))
        if released:
            self.conn.execute(insert(t.credit_notes).values(
                operation_id=op_id, amount_paise=released, reason="Customer declined the repair",
                created_at=at))
        self.queue_erp(wo=job.wo, kind="cancel", at=at, state=OutboxStatus.SYNCED)

    def waiting_and_open(self) -> None:
        for wo, serial, tech, lines, minutes in WAITING:
            body = self.body(wo, serial, tech, lines)
            asked = self.clock.ago(minutes=minutes)
            draft_id = self.draft(body, DraftStatus.AWAITING_APPROVAL, 1, asked - 3 * MIN)
            self.audit(asked, draft_id, tech, "approval.requested",
                       {"draft_id": draft_id, "version": 1, "hash": canonical_hash(body)})
        body = self.body("WO-4515", "DC-03", "T-37", (("CT-01", 1),))
        draft_id = self.draft(body, DraftStatus.AWAITING_CONFIRMATION, 1,
                              self.clock.ago(minutes=9))
        self.decide(draft_id, 1, body, "M-04", self.clock.ago(minutes=3), 4,
                    ApprovalDecision.APPROVED, "Approved", "T-37")
        for wo, serial, tech, note, days in REJECTED:
            first = self.body(wo, serial, tech, (("FM-01", 1),))
            at = self.clock.ago(days=days)
            draft_id = self.draft(first, DraftStatus.CANCELLED, 1, at - 8 * MIN)
            self.decide(draft_id, 1, first, MANAGER_OF[tech], at, 5, ApprovalDecision.REJECTED,
                        note, tech)
            if wo != "WO-4501":
                again = self.body(wo, serial, tech, (("FD-01", 1),))
                self.draft(again, DraftStatus.OPEN, 1, self.clock.ago(minutes=40))

    def sessions_and_latency(self) -> None:
        techs = ["T-17", "T-31", "T-33", "T-35", "T-22", "T-37"]
        open_now = set(techs[:4])
        number = 0
        sample = 0
        for i, tech in enumerate(techs):
            plan = [(60 + i * 0.5, 6), (44 + i * 0.5, 14), (21 + i * 0.3, 12)]
            starts = [self.clock.ago(hours=h) for h, _ in plan]
            spans = [timedelta(minutes=m) for _, m in plan]
            gap = 20 / 60 if tech != "T-37" else 10
            starts.append(starts[2] + spans[2] + timedelta(minutes=gap))
            spans.append(timedelta(minutes=8))
            if tech in open_now:
                starts.append(self.clock.ago(minutes=4 + 3 * i))
                spans.append(timedelta(0))
            else:
                starts.append(self.clock.ago(hours=5))
                spans.append(timedelta(minutes=9))
            for epoch, (start, span) in enumerate(zip(starts, spans, strict=True), start=1):
                number += 1
                is_open = tech in open_now and epoch == len(starts)
                sid = f"seed-ls-{number:02d}"
                self.conn.execute(insert(t.live_sessions).values(
                    id=sid, user_id=tech, epoch=epoch, turn=self.rng.randint(3, 20),
                    started_at=start, closed_at=None if is_open else start + span))
                if start >= self.clock.ago(hours=24):
                    for _ in range(4 if tech != "T-37" else 2):
                        sample += 1
                        ms = self.rng.randint(1100, 2400) + (1800 if sample % 11 == 0 else 0)
                        self.audit(start + timedelta(minutes=self.rng.randint(0, 6)),
                                   f"{sid}:latency:{sample:03d}", tech, "latency.sample",
                                   {"ms": ms, "work_order_id": "WO-4521", "session_id": sid})

    def turns_and_actions(self) -> None:
        recent = [("WO-4522", "T-31", "hi-en", "LM-01"), ("WO-4523", "T-35", "te-en", "DC-03"),
                  ("WO-4521", "T-33", "en", "DC-01"), ("WO-4524", "T-22", "te-en", "LM-02"),
                  ("WO-4511", "T-22", "hi-en", "LM-01"), ("WO-4510", "T-31", "en", "DC-02")]
        for n, (wo, tech, lang, unit) in enumerate(recent):
            at = self.clock.ago(hours=3 + n * 5)
            for k, (speaker, text) in enumerate(SPOKEN[lang]):
                self.conn.execute(insert(t.work_order_turns).values(
                    work_order_id=wo, actor_id=tech if speaker == "user" else None,
                    speaker=speaker, text=text.format(u=unit),
                    created_at=at + timedelta(seconds=20 * k)))
            for k, (kind, outcome, summary) in enumerate([
                    ("heard", "info", SPOKEN[lang][0][1].format(u=unit)[:200]),
                    ("tool_call", "allowed", "Asked for the part and the quantity"),
                    ("decision", "allowed", "The server priced the draft and checked stock")]):
                self.audit(at + timedelta(seconds=30 * k), wo, tech, "agent.action",
                           {"work_order_id": wo, "kind": kind, "outcome": outcome,
                            "summary": summary})

    def flush_outbox(self) -> None:
        """About 40 rows: most synced in seconds, two pending, one failed after five attempts."""
        ctx = self
        rows = sorted(ctx.outbox_rows, key=lambda r: (r["at"], r["wo"], r["kind"]))
        for n, row in enumerate(rows):
            state, synced_at, attempts, error = OutboxStatus.SYNCED, None, 1, None
            created = row["at"]
            if n >= len(rows) - 2:
                state, synced_at, attempts = OutboxStatus.PENDING, None, 0
                created = ctx.clock.ago(minutes=3 if n == len(rows) - 2 else 1)
            elif row["wo"] == "WO-4526" and row["kind"] == "authorise":
                state, attempts = OutboxStatus.FAILED, 5
                error = "Fake ERP adapter: simulated 503 from the office system, retries used up"
            else:
                synced_at = created + timedelta(seconds=1 + (n * 7) % 40)
            wo = row["wo"]
            ctx.conn.execute(insert(t.outbox).values(
                event_id=f"seed-{wo}-{row['kind']}", work_order_id=wo, seq=ctx.next_seq(wo),
                kind=row["kind"],
                payload={"work_order_id": wo, "kind": row["kind"], "seeded": True},
                status=state.value, attempts=attempts, erp_ref=None if synced_at is None else
                f"FAKE-{wo}-{row['kind']}", last_error=error, created_at=created,
                synced_at=synced_at))
