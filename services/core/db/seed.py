"""Synthetic demo data (spec section 2). Every record here is fictional.

`reset()` empties every table and loads the fixture again, so a demo or a test
always starts from the same state. Run as `python -m services.core.db.seed`.
"""
from __future__ import annotations

import json

from sqlalchemy import Connection, text

from services.core.domain.contracts import DraftBody, DraftLine, canonical_hash
from services.core.domain.vocab import Role

TABLES = [
    "equipment_parts", "live_sessions", "usage_meter", "audit_log", "outbox", "credit_notes",
    "completions",
    "operation_lines", "operations", "confirmations", "approvals",
    "draft_versions", "drafts", "stock_mirror", "inventory", "warehouses",
    "work_orders", "equipment", "part_embeddings", "part_aliases", "parts",
    "contract_coverage", "contracts", "clients", "users",
]

USERS = [
    ("T-17", "Ravi", Role.TECHNICIAN, "hi-en"),
    ("T-22", "Suresh", Role.TECHNICIAN, "te-en"),
    ("M-03", "Priya", Role.MANAGER, "en"),
    ("O-01", "Ops Desk", Role.OPS, "en"),
]

# id, name, unit, unit_price_paise, min_qty, max_qty
PARTS = [
    ("PT-01", "Pressure transducer", "pc", 420000, 1, 4),
    ("EV-01", "Expansion valve", "pc", 650000, 1, 2),
    ("RF-410A", "R410A refrigerant gas", "g", 320, 1, 6000),
    ("PT-S", "Pressure transducer (suction)", "pc", 420000, 1, 4),
    ("PT-D", "Pressure transducer (discharge)", "pc", 420000, 1, 4),
]

# alias -> part_id. The frozen schema allows one part per alias.
ALIASES = [
    ("pressure sensor", "PT-01"), ("transducer", "PT-01"), ("pressure wala sensor", "PT-01"),
    ("pressure transducer", "PT-01"),
    ("valve", "EV-01"), ("expansion valve", "EV-01"), ("eev", "EV-01"),
    ("gas", "RF-410A"), ("410 gas", "RF-410A"), ("r410", "RF-410A"), ("r410a", "RF-410A"),
    ("suction sensor", "PT-S"), ("discharge sensor", "PT-D"),
    # One spoken name for two parts: the VRF-05 clarification scenario.
    ("pressure sensor", "PT-S"), ("pressure sensor", "PT-D"),
]

# Parts fitted to each asset. VRF-02 has one pressure sensor, VRF-05 has two.
EQUIPMENT_PARTS = [
    ("VRF-02", "PT-01"), ("VRF-02", "EV-01"), ("VRF-02", "RF-410A"),
    ("VRF-05", "PT-S"), ("VRF-05", "PT-D"), ("VRF-05", "RF-410A"),
]

WAREHOUSES = [
    ("V-17", "Van 17", "van"),
    ("DEPOT-MADHAPUR", "Madhapur depot", "depot"),
    ("PROCUREMENT", "Procurement (2 days)", "procurement"),
]

# warehouse, part, on_hand, reserved
INVENTORY = [
    ("V-17", "RF-410A", 5000, 0),
    ("V-17", "PT-01", 0, 0),
    ("DEPOT-MADHAPUR", "PT-01", 1, 0),
]


def reset(conn: Connection) -> None:
    """Empty every table, then load the fixture. Runs inside the caller's transaction."""
    conn.execute(text("TRUNCATE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE"))
    _load(conn)


def _load(conn: Connection) -> None:
    for u in USERS:
        conn.execute(text("INSERT INTO users (id, name, role, language) VALUES (:i, :n, :r, :l)"),
                     dict(zip(["i", "n", "r", "l"], u, strict=True)))
    conn.execute(text("INSERT INTO clients VALUES ('CL-01', 'Sunrise Hospital (demo)', 800000)"))
    conn.execute(text("INSERT INTO contracts VALUES ('C7', 'CL-01', '2026-01-01', '2027-12-31')"))
    for part_id, covered in [("PT-01", True), ("EV-01", True), ("RF-410A", False),
                             ("PT-S", True), ("PT-D", True)]:
        conn.execute(text("INSERT INTO contract_coverage VALUES ('C7', :p, :c)"),
                     {"p": part_id, "c": covered})
    for part in PARTS:
        conn.execute(text("INSERT INTO parts VALUES (:i, :n, :u, :p, :lo, :hi)"),
                     dict(zip(["i", "n", "u", "p", "lo", "hi"], part, strict=True)))
    for alias, part_id in ALIASES:
        conn.execute(text("INSERT INTO part_aliases VALUES (:a, :p)"), {"a": alias, "p": part_id})
    for serial, model in [("VRF-02", "VRF outdoor unit"), ("VRF-05", "VRF outdoor unit")]:
        conn.execute(text("INSERT INTO equipment VALUES (:s, 'CL-01', 'C7', :m)"),
                     {"s": serial, "m": model})
    for serial, part_id in EQUIPMENT_PARTS:
        conn.execute(text("INSERT INTO equipment_parts VALUES (:s, :p)"),
                     {"s": serial, "p": part_id})
    for wo, serial, status in [("WO-4412", "VRF-02", "open"), ("WO-4301", "VRF-02", "completed"),
                               ("WO-4420", "VRF-05", "open")]:
        conn.execute(text("INSERT INTO work_orders (id, client_id, serial_no, assigned_to, status)"
                          " VALUES (:w, 'CL-01', :s, 'T-17', :st)"),
                     {"w": wo, "s": serial, "st": status})
    for house in WAREHOUSES:
        conn.execute(text("INSERT INTO warehouses VALUES (:i, :n, :k)"),
                     dict(zip(["i", "n", "k"], house, strict=True)))
    for w, p, on_hand, reserved in INVENTORY:
        conn.execute(text("INSERT INTO inventory VALUES (:w, :p, :o, :r)"),
                     {"w": w, "p": p, "o": on_hand, "r": reserved})
    _load_repair_history(conn)


def _load_repair_history(conn: Connection) -> None:
    """PT-01 replaced on VRF-02 19 days ago under WO-4301 (feeds the repeat-repair rule)."""
    body = DraftBody(work_order_id="WO-4301", lines=[DraftLine(part_id="PT-01", qty=1,
                                                               warehouse_id="DEPOT-MADHAPUR")])
    draft_id = conn.execute(
        text("INSERT INTO drafts (work_order_id, kind, version, status, canonical_hash, body)"
             " VALUES ('WO-4301', 'authorise', 1, 'committed', :h, CAST(:b AS jsonb))"
             " RETURNING id"),
        {"h": canonical_hash(body), "b": body.model_dump_json()},
    ).scalar_one()
    conn.execute(
        text("INSERT INTO operations (id, draft_id, version, kind, receipt, committed_at)"
             " VALUES ('OP-WO-4301', :d, 1, 'authorise', CAST(:r AS jsonb),"
             " now() - interval '19 days')"),
        {"d": draft_id, "r": json.dumps({"operation_id": "OP-WO-4301", "history": True})},
    )
    conn.execute(text("INSERT INTO operation_lines VALUES ('OP-WO-4301', 1, 'PT-01',"
                      " 'DEPOT-MADHAPUR', 1, 420000, false)"))


if __name__ == "__main__":
    from services.core.db.engine import make_engine

    with make_engine().begin() as c:
        reset(c)
    print("demo data loaded")
