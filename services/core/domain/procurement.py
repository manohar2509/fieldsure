"""Procurement lines: fulfilment order, lead time range, cost and the wording (CR37).

A procurement line is a part FieldSure does not hold. The server asks the ERP's purchasing to get
it, then follows the request: requested, ordered, received. The ERP Purchase Receipt is the source
of truth for received; Ops may mark it by hand. The technician never confirms receipt.
Pure: no database, no clock, no environment.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from services.core.domain.vocab import Fulfilment

_ORDER = {Fulfilment.REQUESTED: 0, Fulfilment.ORDERED: 1, Fulfilment.RECEIVED: 2}

# Provisional until the owner sets them (docs/enterprise-job-flow-design.md section 14).
DEFAULT_COST_LIMIT_PAISE = 500_000
DEFAULT_LEAD_DAYS = (2, 3)

NOT_RECEIVED = "A part for this job has not arrived yet. Complete the job after it is received"
ALREADY_ORDERED = "The part is already ordered. Ask the office to cancel it"


def cost_limit_paise() -> int:
    raw = os.environ.get("PROCUREMENT_COST_LIMIT_PAISE", "").strip()
    return int(raw) if raw.isdigit() else DEFAULT_COST_LIMIT_PAISE


def default_lead_days() -> tuple[int, int]:
    low, high = os.environ.get("PROCUREMENT_DEFAULT_LEAD_DAYS_MIN", ""), os.environ.get(
        "PROCUREMENT_DEFAULT_LEAD_DAYS_MAX", "")
    if low.isdigit() and high.isdigit() and int(high) >= int(low):
        return int(low), int(high)
    return DEFAULT_LEAD_DAYS


def lead_range(part_min: int | None, part_max: int | None) -> tuple[int, int]:
    """The per-part default when it is set, else the server default."""
    if part_min is not None and part_max is not None:
        return part_min, part_max
    return default_lead_days()


def erp_lead_range(days: int) -> tuple[int, int]:
    """The ERP holds one number per item. Spoken as a range, never a promise."""
    return days, days + 1


def can_advance(current: str | None, new: Fulfilment) -> bool:
    """States only move forward."""
    if current is None:
        return False
    return _ORDER[new] > _ORDER[Fulfilment(current)]


def line_cost_paise(qty: int, unit_cost_paise: int) -> int:
    return qty * unit_cost_paise


def over_limit(total_paise: int, limit_paise: int) -> bool:
    return total_paise > limit_paise


@dataclass(frozen=True)
class PartLine:
    name: str
    fulfilment: str
    eta_min: int | None
    eta_max: int | None


def pending(lines: list[PartLine]) -> list[PartLine]:
    return [ln for ln in lines if ln.fulfilment != Fulfilment.RECEIVED]


def _days(low: int | None, high: int | None, language: str) -> str:
    if low is None or high is None:
        return ""
    span = f"{low}" if low == high else f"{low} to {high}"
    return {"en": f", about {span} days", "hi-en": f", lagbhag {span} din",
            "te-en": f", dadapu {span} rojulu"}.get(language, f", about {span} days")


def source_phrase(low: int | None, high: int | None, language: str | None = None) -> str:
    """How the read-back says where a procurement part comes from."""
    lang = language or "en"
    base = {"en": "ordered", "hi-en": "order hoga", "te-en": "order chestaru"}.get(lang, "ordered")
    return base + _days(low, high, lang)


def to_order_phrase(low: int | None, high: int | None, language: str | None = None) -> str:
    """How a split read-back says a portion is still to be ordered (S1d): "to be ordered, about
    2 to 3 days"."""
    lang = language or "en"
    base = {"en": "to be ordered", "hi-en": "mangwana hai",
            "te-en": "order cheyali"}.get(lang, "to be ordered")
    return base + _days(low, high, lang)


def waiting_note(lines: list[PartLine], language: str | None = None) -> str:
    """The sentence the screen and the voice agent say while a part has not arrived. Empty when
    nothing waits."""
    waiting = pending(lines)
    if not waiting:
        return ""
    lang = language or "en"
    names = ", ".join(ln.name for ln in waiting)
    eta = _days(max((ln.eta_min or 0 for ln in waiting), default=0) or None,
                max((ln.eta_max or 0 for ln in waiting), default=0) or None, lang)
    templates = {
        "en": "Waiting for {names}{eta}. The office tells you when it arrives; "
              "come back then to finish the job.",
        "hi-en": "{names} ka intezaar{eta}. Aane par office batayega; "
                 "tab wapas aakar job poora kijiye.",
        "te-en": "{names} kosam eduruchustunnam{eta}. Vachchaka office cheptundi; "
                 "appudu vachchi job purti cheyandi.",
    }
    template = templates.get(lang, templates["en"])
    return template.format(names=names, eta=eta)
