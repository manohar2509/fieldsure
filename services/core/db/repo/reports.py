"""English service report builder and minimal valid PDF renderer."""

from __future__ import annotations

import textwrap
from collections.abc import Callable

from sqlalchemy import Connection, select

from services.core.db.tables import (
    clients,
    completions,
    credit_notes,
    drafts,
    equipment,
    operation_lines,
    operations,
    parts,
    work_orders,
)


def _money_str(paise: int) -> str:
    return f"Rs {paise // 100}.{paise % 100:02d}"


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def build_service_report(
    conn: Connection,
    work_order_id: str,
    *,
    summary_fn: Callable[[dict], str] | None = None,
) -> dict | None:
    wo = (
        conn.execute(
            select(
                work_orders.c.id,
                work_orders.c.status,
                work_orders.c.client_id,
                work_orders.c.serial_no,
                work_orders.c.assigned_to,
                work_orders.c.version,
                work_orders.c.symptom,
                work_orders.c.site_name,
                work_orders.c.site_address,
                work_orders.c.scheduled_from,
                work_orders.c.scheduled_to,
                clients.c.name.label("client_name"),
                equipment.c.model.label("equipment_model"),
            )
            .select_from(
                work_orders.join(clients, clients.c.id == work_orders.c.client_id).join(
                    equipment, equipment.c.serial_no == work_orders.c.serial_no
                )
            )
            .where(work_orders.c.id == work_order_id)
        )
        .mappings()
        .first()
    )
    if wo is None:
        return None

    op_rows = (
        conn.execute(
            select(
                operations.c.id,
                operations.c.kind,
                operations.c.version,
                operations.c.receipt,
                operations.c.committed_at,
            )
            .select_from(operations.join(drafts, drafts.c.id == operations.c.draft_id))
            .where(drafts.c.work_order_id == work_order_id)
            .order_by(operations.c.committed_at, operations.c.id)
        )
        .mappings()
        .all()
    )

    comp = (
        conn.execute(
            select(completions)
            .select_from(
                completions.join(operations, operations.c.id == completions.c.operation_id).join(
                    drafts, drafts.c.id == operations.c.draft_id
                )
            )
            .where(drafts.c.work_order_id == work_order_id)
            .order_by(completions.c.created_at.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )

    lines_rows = (
        conn.execute(
            select(
                operation_lines.c.operation_id,
                operation_lines.c.part_id,
                parts.c.name,
                parts.c.unit,
                operation_lines.c.warehouse_id,
                operation_lines.c.qty,
                operation_lines.c.unit_price_paise,
                operation_lines.c.billable,
            )
            .select_from(
                operation_lines.join(operations, operations.c.id == operation_lines.c.operation_id)
                .join(drafts, drafts.c.id == operations.c.draft_id)
                .join(parts, parts.c.id == operation_lines.c.part_id)
            )
            .where(
                drafts.c.work_order_id == work_order_id,
                operations.c.kind == ("complete" if comp else "authorise"),
            )
            .order_by(operation_lines.c.line_no)
        )
        .mappings()
        .all()
    )

    credits = (
        conn.execute(
            select(credit_notes.c.operation_id, credit_notes.c.amount_paise, credit_notes.c.reason)
            .select_from(
                credit_notes.join(operations, operations.c.id == credit_notes.c.operation_id).join(
                    drafts, drafts.c.id == operations.c.draft_id
                )
            )
            .where(drafts.c.work_order_id == work_order_id)
            .order_by(credit_notes.c.created_at)
        )
        .mappings()
        .all()
    )

    lines = [
        {
            "part_id": r["part_id"],
            "name": r["name"],
            "unit": r["unit"],
            "warehouse_id": r["warehouse_id"],
            "qty": r["qty"],
            "unit_price_paise": r["unit_price_paise"],
            "billable": r["billable"],
            "amount_paise": r["qty"] * r["unit_price_paise"] if r["billable"] else 0,
        }
        for r in lines_rows
    ]
    gross_paise = sum(ln["amount_paise"] for ln in lines)
    credit_paise = sum(int(c["amount_paise"]) for c in credits)
    report: dict = {
        "work_order_id": wo["id"],
        "status": wo["status"],
        "client_id": wo["client_id"],
        "client_name": wo["client_name"],
        "serial_no": wo["serial_no"],
        "equipment_model": wo["equipment_model"],
        "technician_id": wo["assigned_to"],
        "work_order_version": wo["version"],
        "symptom": wo["symptom"],
        "site_name": wo["site_name"],
        "site_address": wo["site_address"],
        "scheduled_from": _iso(wo["scheduled_from"]),
        "scheduled_to": _iso(wo["scheduled_to"]),
        "operations": [
            {
                "operation_id": r["id"],
                "kind": r["kind"],
                "committed_at": r["committed_at"].isoformat(),
            }
            for r in op_rows
        ],
        "lines": lines,
        "discrepancy": comp["discrepancy"] if comp else None,
        "credit_notes": [
            {
                "operation_id": c["operation_id"],
                "amount_paise": c["amount_paise"],
                "reason": c["reason"],
            }
            for c in credits
        ],
        "gross_paise": gross_paise,
        "credit_paise": credit_paise,
        "net_paise": max(0, gross_paise - credit_paise),
    }
    if summary_fn is not None:
        report["summary"] = summary_fn(report)
    else:
        part_desc = ", ".join(f"{ln['qty']} {ln['unit']} {ln['name']}" for ln in lines) or "none"
        report["summary"] = (
            f"Service report for {wo['id']} ({wo['client_name']}, {wo['serial_no']}): "
            f"status {wo['status']}; parts: {part_desc}; "
            f"net customer charge {_money_str(report['net_paise'])}."
        )
    return report


def _detail_lines(report: dict) -> list[str]:
    """Symptom, site and the scheduled window for the printed report. Never the contact."""
    out: list[str] = []
    if report.get("symptom"):
        out.extend(textwrap.wrap(f"Complaint: {report['symptom']}", 95))
    site = ", ".join(p for p in (report.get("site_name"), report.get("site_address")) if p)
    if site:
        out.extend(textwrap.wrap(f"Site: {site}", 95))
    if report.get("scheduled_from") and report.get("scheduled_to"):
        out.append(f"Scheduled: {report['scheduled_from']} to {report['scheduled_to']}")
    return out


def _signoff_lines(signoff: dict | None) -> list[str]:
    if not signoff:
        return ["Customer sign-off: not yet signed"]
    how = "typed" if signoff["kind"] == "typed" else "drawn"
    return [f"Customer sign-off: {signoff['name']} ({how} signature), {signoff['at']}"]


def _note_lines(notes: str) -> list[str]:
    out: list[str] = []
    for para in notes.splitlines():
        out.extend(textwrap.wrap(para, 95) or [""])
    return ["Work notes:", *out] if notes.strip() else []


def render_pdf(report: dict) -> bytes:
    """Minimal pure-Python PDF 1.4 document containing the service report summary and lines."""
    lines = [
        f"FieldSure Service Report: {report['work_order_id']}",
        f"Client: {report['client_name']} ({report['client_id']})",
        f"Asset: {report['serial_no']} - {report['equipment_model']}",
        f"Status: {report['status']} | Technician: {report['technician_id']}",
        *_detail_lines(report),
        f"Summary: {report['summary']}",
        "Lines:",
    ]
    for ln in report["lines"]:
        lines.append(
            f" - {ln['part_id']} ({ln['name']}): {ln['qty']} {ln['unit']} "
            f"[{'charged' if ln['billable'] else 'covered'}] {_money_str(ln['amount_paise'])}"
        )
    lines.append(f"Net Total: {_money_str(report['net_paise'])}")
    lines.extend(_note_lines(report.get("notes", "")))
    lines.append(f"Photos: {len(report.get('photos', []))}")
    lines.extend(_signoff_lines(report.get("signoff")))
    return _pdf(lines)


def render_customer_pdf(view: dict) -> bytes:
    """The PDF behind the customer link. Built only from the customer view."""
    lines = [
        f"Service Report: {view['work_order_id']}",
        f"Client: {view['client_name']}",
        f"Asset: {view['serial_no']} - {view['equipment_model']}",
        *_detail_lines(view),
        "Parts:",
    ]
    for ln in view["lines"]:
        lines.append(
            f" - {ln['name']}: {ln['qty']} {ln['unit']} "
            f"[{'charged' if ln['billable'] else 'covered'}] {_money_str(ln['amount_paise'])}"
        )
    lines.append(f"Net Total: {_money_str(view['net_paise'])}")
    lines.extend(_note_lines(view.get("notes", "")))
    lines.append(f"Photos: {len(view['photos'])}")
    lines.extend(_signoff_lines(view.get("signoff")))
    lines.append("Progress:")
    lines.extend(f" - {e['at'][:16].replace('T', ' ')}  {e['summary']}" for e in view["timeline"])
    return _pdf(lines)


def _pdf(lines: list[str]) -> bytes:
    def esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream_cmds = ["BT", "/F1 11 Tf", "50 760 Td", "14 TL"]
    for idx, line in enumerate(lines):
        if idx == 0:
            stream_cmds.append(f"({esc(line)}) Tj")
        else:
            stream_cmds.append(f"T* ({esc(line)}) Tj")
    stream_cmds.append("ET")
    stream = "\n".join(stream_cmds).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        ),
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)
