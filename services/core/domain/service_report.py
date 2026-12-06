"""The service report (change request 40): limits, input checks and the customer view.

Pure functions only; nothing here imports a database or a cloud library. The customer view is
built by allow-list from named fields, so a new field on the internal report stays hidden from
the customer until it is added here on purpose. It never carries a phone number, a technician
cap, an approval note, an ERP error, a manager or technician name, or a credit note reason.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime
from enum import StrEnum
from typing import Any

from services.core.domain import timeline as tl

MAX_NOTES = 2000
MAX_PHOTOS_PER_KIND = 3
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_SIGNATURE_CHARS = 60000
MIN_NAME, MAX_NAME = 2, 120
DEFAULT_LINK_HOURS = 72
MAX_LINK_HOURS = 720
DEFAULT_RETENTION_MONTHS = 12
PHOTO_URL_SECONDS = 600
TOKEN_BYTES = 32
_PNG_URL = re.compile(r"^data:image/png;base64,[A-Za-z0-9+/=]+$")


class PhotoKind(StrEnum):
    BEFORE = "before"
    AFTER = "after"


class SignatureKind(StrEnum):
    DRAWN = "drawn"
    TYPED = "typed"


def sniff_image(data: bytes) -> str | None:
    """The image type from the first bytes, or None. The client's header is never trusted."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def clean_name(name: str) -> str | None:
    """The signer's name with spaces tidied, or None when it is not 2 to 120 characters."""
    tidy = " ".join(name.split())
    return tidy if MIN_NAME <= len(tidy) <= MAX_NAME else None


def valid_signature(kind: SignatureKind, data: str, name: str) -> bool:
    """Typed: the typed text must be the signer's name. Drawn: a small PNG data URL."""
    if not data or len(data) > MAX_SIGNATURE_CHARS:
        return False
    if kind == SignatureKind.TYPED:
        return " ".join(data.split()).casefold() == name.casefold()
    return bool(_PNG_URL.match(data))


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(token: str) -> str:
    """Only this hash is stored. The token itself is shown to Ops once and never kept."""
    return hashlib.sha256(token.encode()).hexdigest()


def add_months(moment: datetime, months: int) -> datetime:
    index = moment.month - 1 + months
    year, month = moment.year + index // 12, index % 12 + 1
    day = min(moment.day, [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28,
                           31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return moment.replace(year=year, month=month, day=day)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def customer_view(
    report: dict[str, Any], entries: list[tl.TimelineEntry], photos: list[dict[str, Any]],
    expires_at: datetime,
) -> dict[str, Any]:
    """What the customer link shows. Built field by field; see the module note."""
    signoff = report.get("signoff")
    return {
        "work_order_id": report["work_order_id"],
        "client_name": report["client_name"],
        "serial_no": report["serial_no"],
        "equipment_model": report["equipment_model"],
        "symptom": report.get("symptom"),
        "site_name": report.get("site_name"),
        "site_address": report.get("site_address"),
        "scheduled_from": report.get("scheduled_from"),
        "scheduled_to": report.get("scheduled_to"),
        "notes": report.get("notes", ""),
        "lines": [
            {"name": ln["name"], "unit": ln["unit"], "qty": ln["qty"],
             "billable": ln["billable"], "amount_paise": ln["amount_paise"]}
            for ln in report["lines"]
        ],
        "net_paise": report["net_paise"],
        "signoff": None if not signoff else {
            "name": signoff["name"], "kind": signoff["kind"],
            "data": signoff["data"], "at": signoff["at"]},
        "photos": [
            {"id": p["id"], "kind": p["kind"], "url": p.get("url")} for p in photos],
        "timeline": [e.model_dump(mode="json") for e in tl.customer_safe(entries)],
        "expires_at": _iso(expires_at),
    }
