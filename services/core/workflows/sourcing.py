"""The server's split of a needed quantity across sources (S1d, CR39).

The model proposes the need. This module reads stock and the technician's van and builds the
planner that `apply_patch` calls: van first, then depots, then procurement.
"""
from __future__ import annotations

from dataclasses import replace

from collections.abc import Iterable, Sequence

from sqlalchemy import Connection, select

from services.core.db.repo import store
from services.core.db.tables import technician_profiles, warehouses
from services.core.domain.contracts import DraftLine
from services.core.domain.vocab import WarehouseKind
from services.core.domain import readback, split
from services.core.domain.rules.patching import Catalog
from services.core.workflows import validation


def van_of(conn: Connection, actor_id: str) -> str | None:
    return conn.execute(
        select(technician_profiles.c.van_warehouse_id)
        .where(technician_profiles.c.user_id == actor_id)
    ).scalar_one_or_none()


def catalog_with_plan(
    conn: Connection, actor_id: str, wo: store.WorkOrder, catalog: Catalog
) -> Catalog:
    snap = validation.snapshot(conn, wo)
    van = van_of(conn, actor_id)

    def plan(part_id: str, qty: int) -> list[tuple[str, int]] | None:
        portions = split.plan(part_id, qty, snap.sources, snap.stock, van)
        return [(p.warehouse_id, p.qty) for p in portions] if portions else None

    return replace(catalog, plan=plan)


def source_note(
    conn: Connection, lines: Sequence[DraftLine], touched: Iterable[str]
) -> str | None:
    """Say what the server decided: a part split over sources, or a part that goes to be ordered.
    Only for the parts this patch touched; English, written for the model to repeat."""
    names = {w: (n, k) for w, n, k in conn.execute(
        select(warehouses.c.id, warehouses.c.name, warehouses.c.kind))}
    catalogue = store.load_parts(conn)
    sentences = []
    for part_id in dict.fromkeys(touched):
        group = [ln for ln in lines if ln.part_id == part_id and ln.warehouse_id]
        if not group or part_id not in catalogue:
            continue
        ordered = any(names[ln.warehouse_id or ""][1] == WarehouseKind.PROCUREMENT.value
                      for ln in group)
        if len(group) == 1 and not ordered:
            continue
        unit = catalogue[part_id].unit
        phrases = [
            split.portion_phrase(
                readback.quantity(ln.qty, unit), names[ln.warehouse_id or ""][0],
                "to be ordered"
                if names[ln.warehouse_id or ""][1] == WarehouseKind.PROCUREMENT.value else None,
                "en")
            for ln in group
        ]
        sentences.append(f"{catalogue[part_id].name}: " + ", ".join(phrases))
    return ". ".join(sentences) or None
