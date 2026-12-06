"""S5 worker side: draft or submitted invoice, the tax row, submit and the status read (CR41)."""
import pytest

from services.worker.erp.base import ErpRef, ErpRejected
from services.worker.erp.erpnext import ErpAccounts
from services.worker.erp.fake import FakeErpAdapter
from tests.erp.test_erpnext_orders import ACCOUNTS, Frappe, make

LINES = [{"part_id": "RF-410A", "qty": 1000, "rate_paise": 320, "amount_paise": 320000,
          "client_id": "C-1", "line_no": 1, "warehouse_id": "V-17", "source_kind": "van"}]
TAXED = ErpAccounts(company=ACCOUNTS.company, cost_center=ACCOUNTS.cost_center,
                    income_account=ACCOUNTS.income_account, debit_to=ACCOUNTS.debit_to,
                    gst_account="Output Tax GST - CS")


def terms(mode="finance_review", tax=57600, gstin="29ABCDE1234F1Z5", place="Karnataka"):
    return {"mode": mode, "tax_rate_bp": 1800, "tax_paise": tax, "gstin": gstin,
            "place_of_supply": place}


def invoice_doc(f):
    (doc,) = f.docs["Sales Invoice"].values()
    return doc


def test_finance_review_creates_a_draft_with_one_tax_row_and_the_event_id():
    f = Frappe()
    adapter = make(f, TAXED)
    ref = adapter.create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms())
    doc = invoice_doc(f)
    assert ref.doctype == "Sales Invoice" and doc["docstatus"] == 0
    assert doc["fieldsure_event_id"] == "OP-1:complete:invoice"
    assert doc["taxes"] == [{
        "charge_type": "Actual", "account_head": "Output Tax GST - CS",
        "description": "GST 18 percent", "tax_amount": "576.00", "cost_center": "CoolServ - CS"}]
    assert doc["billing_address_gstin"] == "29ABCDE1234F1Z5"
    assert doc["place_of_supply"] == "Karnataka"


def test_auto_mode_submits_the_invoice():
    f = Frappe()
    make(f, TAXED).create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms("auto"))
    assert invoice_doc(f)["docstatus"] == 1


def test_without_terms_the_invoice_is_submitted_with_no_tax_row_as_before():
    f = Frappe()
    make(f).create_invoice("OP-1:complete:invoice", "WO-1", LINES)
    doc = invoice_doc(f)
    assert doc["docstatus"] == 1 and "taxes" not in doc and "billing_address_gstin" not in doc


def test_no_gstin_means_no_gst_fields():
    f = Frappe()
    make(f, TAXED).create_invoice("OP-1:complete:invoice", "WO-1", LINES,
                                  terms(gstin=None, place=None))
    assert "billing_address_gstin" not in invoice_doc(f) and "place_of_supply" not in invoice_doc(f)


def test_zero_tax_adds_no_row_and_needs_no_account():
    f = Frappe()
    make(f).create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms(tax=0))
    assert "taxes" not in invoice_doc(f)


def test_tax_without_a_gst_account_is_refused_not_guessed():
    f = Frappe()
    with pytest.raises(ErpRejected, match="ERP_GST_ACCOUNT"):
        make(f).create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms())
    assert f.writes == []


def test_a_retry_finds_the_invoice_and_writes_nothing():
    f = Frappe()
    adapter = make(f, TAXED)
    first = adapter.create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms())
    f.writes.clear()
    assert adapter.create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms()) == first
    assert f.writes == []


def test_submit_moves_a_draft_to_submitted_and_a_second_call_writes_nothing():
    f = Frappe()
    adapter = make(f, TAXED)
    ref = adapter.create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms())
    f.writes.clear()
    adapter.submit_invoice("OP-1:invoice_submit", ref)
    assert [(m, b) for m, _, b in f.writes] == [("PUT", {"docstatus": 1})]
    assert invoice_doc(f)["docstatus"] == 1
    f.writes.clear()
    adapter.submit_invoice("OP-1:invoice_submit", ref)
    assert f.writes == []


def test_submit_refuses_a_cancelled_a_missing_and_a_foreign_record():
    f = Frappe()
    adapter = make(f, TAXED)
    ref = adapter.create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms())
    invoice_doc(f)["docstatus"] = 2
    with pytest.raises(ErpRejected):
        adapter.submit_invoice("E", ref)
    with pytest.raises(ErpRejected):
        adapter.submit_invoice("E", ErpRef("Sales Invoice", "SINV-NOPE"))
    with pytest.raises(ErpRejected):
        adapter.submit_invoice("E", ErpRef("Quotation", "Q-1"))


@pytest.mark.parametrize("doc,expected", [
    ({"docstatus": 0, "status": "Draft", "grand_total": 3776.0, "outstanding_amount": 3776.0},
     ("Draft", 0, 377600, 377600)),
    ({"docstatus": 1, "status": "Paid", "grand_total": "3776.00", "outstanding_amount": 0},
     ("Paid", 1, 377600, 0)),
    ({"docstatus": 1, "status": "Overdue", "grand_total": 10.5, "outstanding_amount": 10.5},
     ("Overdue", 1, 1050, 1050))])
def test_invoice_status_is_read_only(doc, expected):
    f = Frappe()
    adapter = make(f, TAXED)
    ref = adapter.create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms())
    invoice_doc(f).update(doc)
    f.writes.clear()
    status = adapter.invoice_status(ref)
    assert (status.status, status.docstatus, status.grand_total_paise,
            status.outstanding_paise) == expected
    assert f.writes == []


def test_invoice_status_of_a_missing_invoice_is_none_and_of_a_return_is_refused():
    f = Frappe()
    adapter = make(f, TAXED)
    assert adapter.invoice_status(ErpRef("Sales Invoice", "SINV-NOPE")) is None
    ref = adapter.create_invoice("OP-1:complete:invoice", "WO-1", LINES, terms())
    invoice_doc(f)["is_return"] = 1
    with pytest.raises(ErpRejected):
        adapter.invoice_status(ref)
    with pytest.raises(ErpRejected):
        adapter.invoice_status(ErpRef("Quotation", "Q-1"))


def test_fake_draft_submit_and_status_follow_the_same_contract():
    erp = FakeErpAdapter()
    ref = erp.create_invoice("E:invoice", "WO-1", LINES, terms())
    assert erp.invoice_status(ref).status == "Draft"
    assert erp.create_invoice("E:invoice", "WO-1", LINES, terms()) == ref
    erp.submit_invoice("E:invoice_submit", ref)
    erp.submit_invoice("E:invoice_submit", ref)
    assert erp.invoice_status(ref).status == "Unpaid" and erp.submits == ["E:invoice_submit"]
    assert erp.invoice_status(ErpRef("Sales Invoice", "nope")) is None
    auto = erp.create_invoice("F:invoice", "WO-2", LINES, terms("auto"))
    assert erp.invoice_status(auto).docstatus == 1
    with pytest.raises(ErpRejected):
        erp.submit_invoice("X", ErpRef("Sales Invoice", "nope"))
