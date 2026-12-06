"""Synthetic demo data (spec section 2). Every record here is fictional.

`reset()` empties every table and loads the fixture again, so a demo or a test
always starts from the same state. Run as `python -m services.core.db.seed`.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, func, insert, text

from services.core.db import tables as t
from services.core.domain.contracts import DraftBody, DraftLine, canonical_hash
from services.core.domain.vocab import DraftKind, DraftStatus, Role

ORGANIZATIONS: list[dict[str, Any]] = [
    {"id": "ORG-DEFAULT", "name": "CoolServ", "slug": "coolserv", "allowed_domains": [],
     "status": "active"},
]

USERS = [
    {"id": "T-17", "org_id": "ORG-DEFAULT", "email": "ravi@coolserv.demo", "name": "Ravi",
     "phone": "+91 00000 00017", "role": Role.TECHNICIAN.value, "status": "active",
     "language": "hi-en"},
    {"id": "T-22", "org_id": "ORG-DEFAULT", "email": "suresh@coolserv.demo", "name": "Suresh",
     "phone": "+91 00000 00022", "role": Role.TECHNICIAN.value, "status": "active",
     "language": "te-en"},
    {"id": "M-03", "org_id": "ORG-DEFAULT", "email": "priya@coolserv.demo", "name": "Priya",
     "phone": "+91 00000 00003", "role": Role.MANAGER.value, "status": "active", "language": "en"},
    {"id": "O-01", "org_id": "ORG-DEFAULT", "email": "ops@coolserv.demo", "name": "Ops Desk",
     "phone": "+91 00000 00001", "role": Role.OPS.value, "status": "active", "language": "en"},
]

TECHNICIAN_PROFILES: list[dict[str, Any]] = [
    {"user_id": "T-17", "manager_id": "M-03", "van_warehouse_id": "V-17",
     "depot_warehouse_id": "DEPOT-MADHAPUR", "preferred_language": "hi-en",
     "default_tech_cap_paise": 300000, "employee_code": "EMP-17", "territory": "Madhapur"},
    {"user_id": "T-22", "manager_id": "M-03", "van_warehouse_id": None,
     "depot_warehouse_id": "DEPOT-MADHAPUR", "preferred_language": "te-en",
     "default_tech_cap_paise": 300000, "employee_code": "EMP-22", "territory": "Gachibowli"},
]

MANAGER_PROFILES: list[dict[str, Any]] = [
    {"user_id": "M-03", "approval_limit_paise": 5000000, "region": "Hyderabad",
     "notify_email": True},
]

PARTS = [
    {"id": "PT-01", "name": "Pressure transducer", "unit": "pc",
     "unit_price_paise": 420000, "min_qty": 1, "max_qty": 4},
    {"id": "EV-01", "name": "Expansion valve", "unit": "pc",
     "unit_price_paise": 650000, "min_qty": 1, "max_qty": 2},
    {"id": "RF-410A", "name": "R410A refrigerant gas", "unit": "g",
     "unit_price_paise": 320, "min_qty": 1, "max_qty": 6000},
    {"id": "PT-S", "name": "Pressure transducer (suction)", "unit": "pc",
     "unit_price_paise": 420000, "min_qty": 1, "max_qty": 4},
    {"id": "PT-D", "name": "Pressure transducer (discharge)", "unit": "pc",
     "unit_price_paise": 420000, "min_qty": 1, "max_qty": 4},
]

# (alias, part id). One spoken name may name several parts.
_ALIASES = [
    ("pressure sensor", "PT-01"), ("transducer", "PT-01"), ("pressure wala sensor", "PT-01"),
    ("pressure transducer", "PT-01"),
    ("valve", "EV-01"), ("expansion valve", "EV-01"), ("eev", "EV-01"),
    ("gas", "RF-410A"), ("410 gas", "RF-410A"), ("r410", "RF-410A"), ("r410a", "RF-410A"),
    ("suction sensor", "PT-S"), ("discharge sensor", "PT-D"),
    # One spoken name for two parts: the VRF-05 clarification scenario.
    ("pressure sensor", "PT-S"), ("pressure sensor", "PT-D"),
]
ALIASES = [{"alias": a, "part_id": p} for a, p in _ALIASES]

# Parts fitted to each asset. VRF-02 has one pressure sensor, VRF-05 has two.
_FITTED = [
    ("VRF-02", "PT-01"), ("VRF-02", "EV-01"), ("VRF-02", "RF-410A"),
    ("VRF-05", "PT-S"), ("VRF-05", "PT-D"), ("VRF-05", "RF-410A"),
]
EQUIPMENT_PARTS = [{"serial_no": s, "part_id": p} for s, p in _FITTED]

WAREHOUSES = [
    {"id": "V-17", "name": "Van 17", "kind": "van"},
    {"id": "DEPOT-MADHAPUR", "name": "Madhapur depot", "kind": "depot"},
    {"id": "PROCUREMENT", "name": "Procurement (2 days)", "kind": "procurement"},
]

_STOCK = [("V-17", "RF-410A", 5000), ("V-17", "PT-01", 0), ("DEPOT-MADHAPUR", "PT-01", 1)]
INVENTORY = [{"warehouse_id": w, "part_id": p, "on_hand": n, "reserved": 0} for w, p, n in _STOCK]

COVERAGE = [  # contract C7: parts covered, refrigerant excluded
    {"contract_id": "C7", "part_id": p, "covered": covered}
    for p, covered in [("PT-01", True), ("EV-01", True), ("RF-410A", False),
                       ("PT-S", True), ("PT-D", True)]
]

EQUIPMENT = [{"serial_no": s, "client_id": "CL-01", "contract_id": "C7",
              "model": "VRF outdoor unit"} for s in ("VRF-02", "VRF-05")]

# Synthetic job detail (CR35): fake names and 555-style numbers only.
_JOB_DETAIL = {
    "WO-4412": {
        "symptom": "Outdoor unit trips on high pressure after about ten minutes of running",
        "site_name": "Sunrise Hospital, East Block",
        "site_address": "Plot 12, Road 4, Madhapur, Hyderabad 500081",
        "contact_name": "Anil Rao (facilities)", "contact_phone": "+91 555 010 4412",
    },
    "WO-4301": {
        "symptom": "Compressor contactor replaced after repeated tripping",
        "site_name": "Sunrise Hospital, East Block",
        "site_address": "Plot 12, Road 4, Madhapur, Hyderabad 500081",
        "contact_name": "Anil Rao (facilities)", "contact_phone": "+91 555 010 4412",
    },
    "WO-4420": {
        "symptom": "Fan motor noise and weak airflow on the second floor ward",
        "site_name": "Sunrise Hospital, West Wing",
        "site_address": "Plot 14, Road 4, Madhapur, Hyderabad 500081",
        "contact_name": "Meena Iyer (ward in charge)", "contact_phone": "+91 555 010 4420",
    },
}

WORK_ORDERS = [
    {"id": w, "client_id": "CL-01", "serial_no": s, "assigned_to": "T-17", "status": status,
     **_JOB_DETAIL[w]}
    for w, s, status in [("WO-4412", "VRF-02", "open"), ("WO-4301", "VRF-02", "completed"),
                         ("WO-4420", "VRF-05", "open")]
]


def reset(conn: Connection) -> None:
    """Empty every table, then load the fixture. Runs inside the caller's transaction."""
    names = ", ".join(table.name for table in t.metadata.sorted_tables)
    conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    _load(conn)


def _load(conn: Connection) -> None:
    conn.execute(insert(t.organizations), ORGANIZATIONS)
    conn.execute(insert(t.users), USERS)
    conn.execute(insert(t.clients).values(
        id="CL-01", name="Sunrise Hospital (demo)", preapproval_cap_paise=800000))
    conn.execute(insert(t.contracts).values(
        id="C7", client_id="CL-01", valid_from=date(2026, 1, 1), valid_to=date(2027, 12, 31)))
    conn.execute(insert(t.contract_coverage), COVERAGE)
    conn.execute(insert(t.parts), PARTS)
    conn.execute(insert(t.part_aliases), ALIASES)
    conn.execute(insert(t.equipment), EQUIPMENT)
    conn.execute(insert(t.equipment_parts), EQUIPMENT_PARTS)
    conn.execute(insert(t.warehouses), WAREHOUSES)
    conn.execute(insert(t.technician_profiles), TECHNICIAN_PROFILES)
    conn.execute(insert(t.manager_profiles), MANAGER_PROFILES)
    conn.execute(insert(t.work_orders), WORK_ORDERS)
    conn.execute(insert(t.inventory), INVENTORY)
    _load_repair_history(conn)


def _load_repair_history(conn: Connection) -> None:
    """PT-01 replaced on VRF-02 19 days ago under WO-4301 (feeds the repeat-repair rule)."""
    body = DraftBody(work_order_id="WO-4301", lines=[DraftLine(part_id="PT-01", qty=1,
                                                               warehouse_id="DEPOT-MADHAPUR")])
    draft_id = conn.execute(insert(t.drafts).values(
        work_order_id="WO-4301", kind=DraftKind.AUTHORISE.value, version=1,
        status=DraftStatus.COMMITTED.value, canonical_hash=canonical_hash(body),
        body=body.model_dump(mode="json"),
    ).returning(t.drafts.c.id)).scalar_one()
    conn.execute(insert(t.operations).values(
        id="OP-WO-4301", draft_id=draft_id, version=1, kind=DraftKind.AUTHORISE.value,
        receipt={"operation_id": "OP-WO-4301", "history": True},
        committed_at=func.now() - timedelta(days=19)))
    conn.execute(insert(t.operation_lines).values(
        operation_id="OP-WO-4301", line_no=1, part_id="PT-01", warehouse_id="DEPOT-MADHAPUR",
        qty=1, unit_price_paise=420000, billable=False))


if __name__ == "__main__":
    from services.core.db.engine import make_engine
    from services.core.db.seed_dashboard import reset_demo

    with make_engine().begin() as c:
        reset_demo(c)
    print("demo data loaded")
