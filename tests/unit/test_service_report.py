"""The service report rules that need no database (change request 40)."""
from datetime import UTC, datetime, timedelta

import pytest

from services.core.domain import service_report as sr
from services.core.domain import timeline as tl
from services.core.platform.photos import InMemoryPhotoStore, PhotoStorageError

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 "


def test_image_type_comes_from_the_bytes():
    assert sr.sniff_image(JPEG) == "image/jpeg"
    assert sr.sniff_image(PNG) == "image/png"
    assert sr.sniff_image(WEBP) == "image/webp"


@pytest.mark.parametrize("data", [b"", b"GIF89a....", b"<svg onload=alert(1)>", b"%PDF-1.4"])
def test_other_files_are_not_images(data):
    assert sr.sniff_image(data) is None


def test_typed_signature_must_match_the_name():
    assert sr.valid_signature(sr.SignatureKind.TYPED, "  asha   rao ", "Asha Rao")
    assert not sr.valid_signature(sr.SignatureKind.TYPED, "Someone Else", "Asha Rao")
    assert not sr.valid_signature(sr.SignatureKind.TYPED, "", "Asha Rao")


def test_drawn_signature_is_a_small_png_data_url():
    assert sr.valid_signature(sr.SignatureKind.DRAWN, "data:image/png;base64,iVBORw0KGgo=", "A B")
    assert not sr.valid_signature(sr.SignatureKind.DRAWN, "data:text/html;base64,PHA+", "A B")
    assert not sr.valid_signature(sr.SignatureKind.DRAWN, "javascript:alert(1)", "A B")
    big = "data:image/png;base64," + "A" * sr.MAX_SIGNATURE_CHARS
    assert not sr.valid_signature(sr.SignatureKind.DRAWN, big, "A B")


def test_name_is_tidied_and_bounded():
    assert sr.clean_name("  Asha   Rao ") == "Asha Rao"
    assert sr.clean_name("A") is None
    assert sr.clean_name("x" * 121) is None


def test_tokens_are_long_unique_and_stored_only_as_a_hash():
    a, b = sr.new_token(), sr.new_token()
    assert a != b and len(a) >= 43
    assert sr.hash_token(a) != a and sr.hash_token(a) == sr.hash_token(a)
    assert sr.hash_token(a) != sr.hash_token(b)


def test_retention_adds_whole_months_and_clamps_the_day():
    assert sr.add_months(datetime(2026, 12, 6, tzinfo=UTC), 12) == datetime(2027, 12, 6, tzinfo=UTC)
    assert sr.add_months(datetime(2026, 1, 31, tzinfo=UTC), 1) == datetime(2026, 2, 28, tzinfo=UTC)
    assert sr.add_months(datetime(2027, 12, 31, tzinfo=UTC), 2) == datetime(2028, 2, 29, tzinfo=UTC)


def test_fake_store_signed_link_works_only_for_a_stored_object():
    store = InMemoryPhotoStore()
    store.put("k", JPEG, "image/jpeg")
    assert store.signed_url("k", 60).startswith("memory://private/k?expires=")
    store.delete("k")
    store.delete("k")
    with pytest.raises(PhotoStorageError):
        store.signed_url("k", 60)


def _entry(kind, **kw):
    base = {"id": f"e-{kind}", "at": datetime(2026, 12, 6, tzinfo=UTC), "kind": kind,
            "summary": "internal"}
    return tl.TimelineEntry(**{**base, **kw})


def _report():
    return {
        "work_order_id": "WO-1", "client_name": "Sunrise", "serial_no": "S1",
        "equipment_model": "AC", "symptom": "No cooling", "site_name": "Block A",
        "site_address": "Hyderabad", "scheduled_from": None, "scheduled_to": None,
        "notes": "Replaced the gas",
        "lines": [{"part_id": "P1", "name": "Gas", "unit": "g", "qty": 5, "billable": True,
                   "amount_paise": 500, "warehouse_id": "V-17", "unit_price_paise": 100}],
        "net_paise": 500, "technician_id": "T-17", "contact_phone": "+91 99999 11111",
        "contact_name": "Ravi", "tech_cap_paise": 300000, "credit_notes": [{"reason": "oops"}],
        "discrepancy": "secret", "signoff": {"name": "Asha Rao", "kind": "typed",
                                              "data": "Asha Rao", "at": "2026-12-06T10:00:00"},
    }


def test_customer_view_has_only_the_allowed_fields():
    entries = [
        _entry(tl.EntryKind.CREATED, actor_name="Ops Olga", refs=["x"]),
        _entry(tl.EntryKind.APPROVED, note="manager note: too costly", actor_name="Mina"),
        _entry(tl.EntryKind.ERP_FAILED, error="HTTP 500 secret"),
        _entry(tl.EntryKind.INVOICE, refs=["ACC-SINV-1", "other"]),
    ]
    view = sr.customer_view(_report(), entries, [{"id": "p", "kind": "before", "url": "u"}],
                            datetime.now(UTC) + timedelta(hours=1))
    text = repr(view)
    for hidden in ("+91", "Ravi", "300000", "T-17", "oops", "secret", "too costly", "Mina",
                   "Olga", "HTTP 500", "V-17", "P1", "other"):
        assert hidden not in text, hidden
    assert [e["kind"] for e in view["timeline"]] == ["created", "invoice"]
    assert view["timeline"][1]["refs"] == ["ACC-SINV-1"]
    assert view["notes"] == "Replaced the gas" and view["signoff"]["name"] == "Asha Rao"
    assert view["lines"][0] == {"name": "Gas", "unit": "g", "qty": 5, "billable": True,
                                "amount_paise": 500}


def test_a_new_internal_field_stays_hidden_until_listed():
    report = _report() | {"brand_new_internal_field": "hidden"}
    view = sr.customer_view(report, [], [], datetime.now(UTC))
    assert "brand_new_internal_field" not in view and "hidden" not in repr(view)
