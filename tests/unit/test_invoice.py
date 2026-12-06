"""Invoice mode, GST rounding, GSTIN format and ERP status words (CR41). Pure, no database."""
import pytest
from pydantic import ValidationError

from services.core.domain import invoice
from services.core.domain.vocab import InvoiceMode, InvoiceState
from services.worker.outbox.payload import InvoiceTermsSnapshot


@pytest.mark.parametrize("subtotal,rate,tax", [
    (0, 1800, 0),
    (100000, 1800, 18000),       # Rs 1,000.00 -> Rs 180.00
    (1, 1800, 0),                # 0.18 paise rounds down
    (3, 1800, 1),                # 0.54 paise rounds up
    (25, 2000, 5),               # exactly 5.0
    (275, 1800, 50),             # 49.5 rounds half up to 50
    (274, 1800, 49),             # 49.32 rounds down
    (123456789, 1800, 22222222),
    (100000, 0, 0),
])
def test_gst_rounds_half_up_in_integer_paise(subtotal, rate, tax):
    assert invoice.gst_paise(subtotal, rate) == tax
    assert isinstance(invoice.gst_paise(subtotal, rate), int)


@pytest.mark.parametrize("subtotal,rate", [(-1, 1800), (100, -1), (100, 2801)])
def test_gst_refuses_a_negative_amount_or_an_impossible_rate(subtotal, rate):
    with pytest.raises(ValueError):
        invoice.gst_paise(subtotal, rate)


def test_default_mode_is_finance_review_and_an_unknown_value_never_auto_submits(monkeypatch):
    monkeypatch.delenv("INVOICE_MODE", raising=False)
    assert invoice.invoice_mode() == InvoiceMode.FINANCE_REVIEW
    for raw, mode in [("auto", InvoiceMode.AUTO), ("AUTO", InvoiceMode.AUTO),
                      ("finance_review", InvoiceMode.FINANCE_REVIEW),
                      ("submit-now", InvoiceMode.FINANCE_REVIEW), ("", InvoiceMode.FINANCE_REVIEW)]:
        monkeypatch.setenv("INVOICE_MODE", raw)
        assert invoice.invoice_mode() == mode


def test_gst_rate_default_is_18_percent_and_bad_values_fall_back(monkeypatch):
    monkeypatch.delenv("GST_RATE_BP", raising=False)
    assert invoice.gst_rate_bp() == 1800
    monkeypatch.setenv("GST_RATE_BP", "500")
    assert invoice.gst_rate_bp() == 500
    for bad in ("abc", "-5", "2900", "18.5"):
        monkeypatch.setenv("GST_RATE_BP", bad)
        assert invoice.gst_rate_bp() == 1800


@pytest.mark.parametrize("gstin", ["29ABCDE1234F1Z5", "36AAAAA0000A1Z5", "07AABCU9603R1ZM"])
def test_valid_gstin(gstin):
    assert invoice.valid_gstin(gstin)


@pytest.mark.parametrize("gstin", [
    "", "29ABCDE1234F1Z", "29ABCDE1234F1Z55", "29abcde1234f1z5", "ABABCDE1234F1Z5",
    "29ABCDE1234F1X5", "29ABCDE1234F0Z5", "29ABCDE12345FZ5", " 29ABCDE1234F1Z5"])
def test_invalid_gstin(gstin):
    assert not invoice.valid_gstin(gstin)


@pytest.mark.parametrize("word,state", [
    ("Draft", InvoiceState.DRAFT_PENDING_REVIEW), ("Unpaid", InvoiceState.INVOICED),
    ("Partly Paid", InvoiceState.INVOICED), ("Submitted", InvoiceState.INVOICED),
    ("Paid", InvoiceState.PAID), ("Overdue", InvoiceState.OVERDUE)])
def test_erp_status_words_map_to_states(word, state):
    assert invoice.state_from_erp(word) == state


@pytest.mark.parametrize("word", ["Cancelled", "Return", "Credit Note Issued", "", None, "???"])
def test_other_erp_status_words_change_nothing(word):
    assert invoice.state_from_erp(word) is None


def test_terms_total_is_subtotal_plus_tax(monkeypatch):
    monkeypatch.setenv("INVOICE_MODE", "auto")
    monkeypatch.delenv("GST_RATE_BP", raising=False)
    terms = invoice.terms_for(100000, "29ABCDE1234F1Z5", "Karnataka")
    assert (terms.tax_paise, terms.total_paise) == (18000, 118000)
    assert terms.as_payload()["mode"] == "auto"
    InvoiceTermsSnapshot.model_validate(terms.as_payload())


def test_snapshot_refuses_a_tax_that_breaks_the_rounding_rule():
    good = invoice.terms_for(100000, None, None).as_payload()
    for patch in ({"tax_paise": 17999}, {"total_paise": 1}, {"tax_rate_bp": 2900}):
        with pytest.raises(ValidationError):
            InvoiceTermsSnapshot.model_validate({**good, **patch})
