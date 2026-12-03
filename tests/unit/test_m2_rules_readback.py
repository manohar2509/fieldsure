"""Rules and readback have positive and negative cases without external services."""

import pytest

from services.core.domain import readback
from services.core.domain.contracts import DraftBody, DraftLine, ErrorCode
from services.core.domain.results import PartInfo
from services.core.domain.rules.evaluate import Snapshot, evaluate


def body(**kw):
    return DraftBody(
        work_order_id="WO",
        lines=[
            DraftLine(
                part_id="GAS",
                qty=2000,
                warehouse_id="VAN",
                coverage="excluded",
                billable=True,
                rate_paise=320,
                amount_paise=640000,
                **kw,
            )
        ],
    )


def snapshot(**kw):
    return Snapshot(
        **{
            **{
                "limits": {"GAS": (100, 10000)},
                "fitted": {"GAS"},
                "stock": {("VAN", "GAS"): 5000},
                "sources": {"VAN": "van", "BUY": "procurement"},
                "tech_cap_paise": 640000,
                "client_cap_paise": 640000,
            },
            **kw,
        }
    )


def codes(result):
    return {f.code for f in result if f.code}


def test_valid_equal_caps_and_stock():
    assert not codes(evaluate(body(), snapshot()))


@pytest.mark.parametrize(
    "changes,expected",
    [
        ({"fitted": set()}, ErrorCode.UNKNOWN_PART),
        ({"limits": {"GAS": (100, 1999)}}, ErrorCode.QTY_OUT_OF_RANGE),
        ({"stock": {}}, ErrorCode.INSUFFICIENT_STOCK),
        ({"tech_cap_paise": 639999}, ErrorCode.TECH_CAP_EXCEEDED),
        ({"client_cap_paise": 639999}, ErrorCode.CLIENT_CAP_EXCEEDED),
        ({"committed_paise": 1}, ErrorCode.CLIENT_CAP_EXCEEDED),
        ({"history": {"GAS": [("WO-old", 19)]}}, ErrorCode.REPEAT_REPAIR),
    ],
)
def test_rule_refusals(changes, expected):
    assert expected in codes(evaluate(body(), snapshot(**changes)))


def test_unknown_coverage_and_empty_draft():
    draft = body()
    draft.lines[0].coverage = "unknown"
    assert ErrorCode.NOT_COVERED in codes(evaluate(draft, snapshot()))
    draft.lines.clear()
    assert ErrorCode.QTY_OUT_OF_RANGE in codes(evaluate(draft, snapshot()))


def test_procurement_and_unset_source():
    draft = body()
    draft.lines[0].warehouse_id = "BUY"
    assert ErrorCode.INSUFFICIENT_STOCK not in codes(evaluate(draft, snapshot(stock={})))
    draft.lines[0].warehouse_id = None
    findings = evaluate(draft, snapshot())
    assert ErrorCode.INSUFFICIENT_STOCK in codes(findings)
    assert next(f for f in findings if f.code == ErrorCode.INSUFFICIENT_STOCK).options == [
        "GAS@BUY",
        "GAS@VAN",
    ]


@pytest.mark.parametrize("language", ["en", "hi-en", "te-en", None, "unknown"])
def test_every_critical_field_is_in_server_text(language):
    text, critical = readback.build(
        body(),
        {"GAS": PartInfo(part_id="GAS", name="R410A gas", unit="g", min_qty=100, max_qty=10000)},
        {"VAN": "Van"},
        [("gas", "GAS"), ("sensor", "GAS"), ("sensor", "OTHER")],
        language,
    )
    normalized = text.lower().replace(",", "")
    assert all(any(option in normalized for option in item.split("|")) for item in critical)
    assert "sensor" not in "|".join(critical)
    assert "2 kg" in text and "₹6,400" in text


@pytest.mark.parametrize(
    "qty,expected", [(2500, "2.5 kg"), (2001, "2.001 kg"), (300, "300 g"), (1000, "1 kg")]
)
def test_quantity_uses_exact_integers(qty, expected):
    assert readback.quantity(qty, "g") == expected
    assert readback.quantity(qty, "pc") == str(qty)


def test_money_indian_groups_and_paise():
    assert readback.money(123456789) == "12,34,567.89"
    assert readback.money(123456789, grouped=False) == "1234567.89"
