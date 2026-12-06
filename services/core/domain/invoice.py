"""Invoice mode, GST and the invoice state words (CR41).

Pure apart from reading the environment. Money is integer paise.

Rounding rule (written down, tested): the tax is one line on the whole invoice, not one per item.
tax = round_half_up(subtotal * rate_basis_points / 10000), done in integers as
(subtotal * rate + 5000) // 10000. The invoice total is subtotal plus tax. Rate 18 percent is
1800 basis points. Credit notes carry no tax in this slice.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

from services.core.domain.vocab import InvoiceMode, InvoiceState

# Provisional owner default (6 Dec 2026): 18 percent GST, finance reviews invoices.
DEFAULT_GST_RATE_BP = 1800
MAX_GST_RATE_BP = 2800
DEFAULT_MODE = InvoiceMode.FINANCE_REVIEW

# 15 characters: 2 digit state code, 10 character PAN, entity digit, Z, check character.
# The format is checked here and nowhere else. There is no lookup against the GST portal.
GSTIN_PATTERN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")

# ERP status word to our state. Anything else (Cancelled, Return) leaves the state alone.
_ERP_STATES = {
    "draft": InvoiceState.DRAFT_PENDING_REVIEW,
    "submitted": InvoiceState.INVOICED,
    "unpaid": InvoiceState.INVOICED,
    "partly paid": InvoiceState.INVOICED,
    "unpaid and discounted": InvoiceState.INVOICED,
    "partly paid and discounted": InvoiceState.INVOICED,
    "paid": InvoiceState.PAID,
    "overdue": InvoiceState.OVERDUE,
    "overdue and discounted": InvoiceState.OVERDUE,
}


def invoice_mode() -> InvoiceMode:
    raw = os.environ.get("INVOICE_MODE", "").strip().lower()
    try:
        return InvoiceMode(raw) if raw else DEFAULT_MODE
    except ValueError:
        return DEFAULT_MODE  # an unknown value never turns auto-submit on


def gst_rate_bp() -> int:
    raw = os.environ.get("GST_RATE_BP", "").strip()
    if raw.isdigit() and int(raw) <= MAX_GST_RATE_BP:
        return int(raw)
    return DEFAULT_GST_RATE_BP


def gst_paise(subtotal_paise: int, rate_bp: int) -> int:
    if subtotal_paise < 0 or not 0 <= rate_bp <= MAX_GST_RATE_BP:
        raise ValueError("subtotal and rate must not be negative; rate is at most 28 percent")
    return (subtotal_paise * rate_bp + 5000) // 10000


def valid_gstin(value: str) -> bool:
    return bool(GSTIN_PATTERN.fullmatch(value))


def state_from_erp(status: str | None) -> InvoiceState | None:
    return _ERP_STATES.get((status or "").strip().lower())


@dataclass(frozen=True)
class InvoiceTerms:
    mode: InvoiceMode
    subtotal_paise: int
    tax_rate_bp: int
    tax_paise: int
    gstin: str | None
    place_of_supply: str | None

    @property
    def total_paise(self) -> int:
        return self.subtotal_paise + self.tax_paise

    def as_payload(self) -> dict:
        return {"mode": self.mode.value, "subtotal_paise": self.subtotal_paise,
                "tax_rate_bp": self.tax_rate_bp, "tax_paise": self.tax_paise,
                "total_paise": self.total_paise, "gstin": self.gstin,
                "place_of_supply": self.place_of_supply}


def terms_for(subtotal_paise: int, gstin: str | None, place_of_supply: str | None) -> InvoiceTerms:
    rate = gst_rate_bp()
    return InvoiceTerms(invoice_mode(), subtotal_paise, rate, gst_paise(subtotal_paise, rate),
                        gstin, place_of_supply)
