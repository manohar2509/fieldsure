"""The stock mirror: the last stock read from the ERP, kept in `stock_mirror` (design 4.6).

Before the rules run, a job's parts are read from the ERP and written here. If the ERP is slow
or down, the mirror stands in while its rows are under 60 seconds old, and the caller is told
the answer came from the mirror so the technician can hear that. Older rows are never used.

The functions run in the caller's transaction. Time is the database clock at the moment of use,
not the start of the transaction.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import Connection, delete, func, insert, select

from services.core.db.repo import store
from services.core.db.tables import stock_mirror
from services.worker.erp.base import ErpAdapter, ErpUnavailable, StockLevel

FRESH_FOR = timedelta(seconds=60)


class UnknownWorkOrder(Exception):
    pass


@dataclass(frozen=True)
class StockSnapshot:
    levels: list[StockLevel]
    from_mirror: bool


def refresh(conn: Connection, erp: ErpAdapter, part_ids: list[str]) -> list[StockLevel]:
    """Read the parts from the ERP and replace their mirror rows. Raises ErpError on failure."""
    levels = erp.get_stock(part_ids)
    conn.execute(delete(stock_mirror).where(stock_mirror.c.part_id.in_(part_ids)))
    if levels:
        conn.execute(insert(stock_mirror).values([
            {"warehouse_id": s.warehouse_id, "part_id": s.part_id, "actual_qty": s.actual_qty,
             "reserved_qty": s.reserved_qty, "fetched_at": func.clock_timestamp()}
            for s in levels]))
    return levels


def fresh_levels(conn: Connection, part_ids: list[str]) -> list[StockLevel]:
    """Mirror rows for these parts that are under 60 seconds old, and only those."""
    rows = conn.execute(select(stock_mirror).where(
        stock_mirror.c.part_id.in_(part_ids),
        stock_mirror.c.fetched_at > func.clock_timestamp() - FRESH_FOR,
    ).order_by(stock_mirror.c.part_id, stock_mirror.c.warehouse_id))
    return [StockLevel(r.warehouse_id, r.part_id, r.actual_qty, r.reserved_qty) for r in rows]


def stock_for_parts(conn: Connection, erp: ErpAdapter, part_ids: list[str]) -> StockSnapshot:
    """Live stock, or the mirror when the ERP is unreachable and every part has a fresh row.

    Raises ErpUnavailable when the ERP is unreachable and the mirror cannot answer for every part.
    """
    try:
        return StockSnapshot(refresh(conn, erp, part_ids), from_mirror=False)
    except ErpUnavailable as err:
        levels = fresh_levels(conn, part_ids)
        if {s.part_id for s in levels} != set(part_ids):
            raise ErpUnavailable("ERP is not reachable and the stock mirror is too old") from err
        return StockSnapshot(levels, from_mirror=True)


def stock_for_job(conn: Connection, erp: ErpAdapter, work_order_id: str) -> StockSnapshot:
    """Stock for the parts fitted to the job's equipment. Raises UnknownWorkOrder."""
    wo = store.get_work_order(conn, work_order_id)
    if wo is None:
        raise UnknownWorkOrder(work_order_id)
    return stock_for_parts(conn, erp, sorted(store.fitted_parts(conn, wo.serial_no)))
