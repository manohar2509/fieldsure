"""Job detail fields of a work order (CR36): validation and the SLA due time.

Plain text for people. No rule, price or draft hash ever reads these fields.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

SLA_HOURS = {"urgent": 4, "high": 8, "normal": 24, "low": 72}

SYMPTOM_MIN, SYMPTOM_MAX = 5, 500
SITE_NAME_MAX, SITE_ADDRESS_MAX, CONTACT_NAME_MAX = 200, 400, 120
PHONE_MIN, PHONE_MAX = 7, 20
_PHONE = re.compile(r"^\+?[0-9][0-9 \-]*$")

TEXT_FIELDS = ("symptom", "site_name", "site_address", "contact_name", "contact_phone")
TIME_FIELDS = ("scheduled_from", "scheduled_to")
DETAIL_FIELDS = TEXT_FIELDS + TIME_FIELDS

_LIMITS = {
    "symptom": (SYMPTOM_MIN, SYMPTOM_MAX),
    "site_name": (1, SITE_NAME_MAX),
    "site_address": (1, SITE_ADDRESS_MAX),
    "contact_name": (1, CONTACT_NAME_MAX),
    "contact_phone": (PHONE_MIN, PHONE_MAX),
}


class InvalidDetail(ValueError):
    """A detail field is out of range. The message names the field and the limit, never a value."""


def sla_due_at(created_at: datetime, priority: str) -> datetime:
    return created_at + timedelta(hours=SLA_HOURS.get(priority, SLA_HOURS["normal"]))


def clean_text(name: str, value: str | None) -> str | None:
    """Trim; empty means not set. Raises InvalidDetail when the length or format is wrong."""
    if value is None:
        return None
    text = " ".join(value.split()) if name != "symptom" else value.strip()
    if text == "":
        return None
    low, high = _LIMITS[name]
    if not low <= len(text) <= high:
        raise InvalidDetail(f"{name} must be {low} to {high} characters")
    if name == "contact_phone" and not _PHONE.match(text):
        raise InvalidDetail("contact_phone may hold only digits, spaces, plus and dash")
    return text


def check_schedule(start: datetime | None, end: datetime | None) -> None:
    if start is not None and end is not None and not start < end:
        raise InvalidDetail("scheduled_from must be before scheduled_to")


def clean_details(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate the fields present in `raw`; fields not present are not returned."""
    out: dict[str, Any] = {}
    for name in TEXT_FIELDS:
        if name in raw:
            out[name] = clean_text(name, raw[name])
    for name in TIME_FIELDS:
        if name in raw:
            out[name] = raw[name]
    return out


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None
