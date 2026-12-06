"""The live acceptance script, run against the fake adapter and a small in-memory Frappe server.

No network. The in-memory server only imitates the parts of the Frappe REST API the script uses:
unique `fieldsure_event_id`, `modified` checks on update, filters, delete.
"""
import itertools
import json
from urllib.parse import unquote

import httpx
import pytest

from erp import live_gate
from erp.live_gate import FAIL, PASS, SKIP

BINDINGS = {
    "WO-4412:RF-410A:V-17": {"voucher_no": "SO-1", "voucher_detail_no": "so-gas", "company": "CoolServ",
                             "warehouse": "V-17 - CS", "stock_uom": "Gram", "available_qty": 5000, "voucher_qty": 5000},
    "WO-4412:PT-01:DEPOT-MADHAPUR": {"voucher_no": "SO-1", "voucher_detail_no": "so-sensor", "company": "CoolServ",
                                     "warehouse": "DEPOT-MADHAPUR - CS", "stock_uom": "Nos", "available_qty": 1,
                                     "voucher_qty": 1},
}
SECRET = "s3cr3t-value"
ENV = {"ERP_BASE_URL": "https://erp.example.test", "ERP_API_KEY": "key-value", "ERP_API_SECRET": SECRET,
       "ERP_RESERVATION_BINDINGS_JSON": json.dumps(BINDINGS),
       "ERP_WAREHOUSE_MAP_JSON": json.dumps({"V-17": "V-17 - CS", "DEPOT-MADHAPUR": "DEPOT-MADHAPUR - CS"})}


class FakeFrappe(httpx.BaseTransport):
    def __init__(self, *, custom_fields: list[dict] | None = None) -> None:
        self.docs: dict[str, dict[str, dict]] = {"Stock Reservation Entry": {}, "Quotation": {},
                                                 "Maintenance Visit": {}}
        self.seq = itertools.count(1)
        self.requests: list[tuple[str, str]] = []
        self.custom_fields = custom_fields if custom_fields is not None else [
            {"dt": dt, "fieldname": fn, "unique": int(fn == "fieldsure_event_id"), "allow_on_submit": int(fn != "fieldsure_event_id")}
            for dt in ("Stock Reservation Entry", "Quotation") for fn in ("fieldsure_event_id", "fieldsure_last_event_id")
        ] + [{"dt": "Maintenance Visit", "fieldname": "fieldsure_event_id", "unique": 1, "allow_on_submit": 0}]

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path))
        path = unquote(request.url.path)
        params = dict(request.url.params)
        if path.endswith("get_versions"):
            return _ok({"message": {"frappe": {"version": "15.1.0"}, "erpnext": {"version": "15.2.0"}}})
        parts = path.removeprefix("/api/resource/").split("/")
        doctype, name = parts[0], parts[1] if len(parts) > 1 else None
        if request.method == "GET" and name is None:
            return _ok({"data": self._list(doctype, json.loads(params.get("filters", "[]")))})
        if request.method == "GET":
            doc = self.docs.get(doctype, {}).get(name or "")
            return _ok({"data": doc}) if doc else httpx.Response(404, json={})
        if request.method == "POST":
            body = json.loads(request.content)
            if any(d.get("fieldsure_event_id") == body["fieldsure_event_id"] for d in self.docs[doctype].values()):
                return httpx.Response(409, json={})
            new = f"{doctype[:3].upper()}-{next(self.seq)}"
            self.docs[doctype][new] = {"name": new, "docstatus": 0, "modified": "1", **body}
            return _ok({"data": self.docs[doctype][new]})
        doc = self.docs[doctype].get(name or "")
        if doc is None:
            return httpx.Response(404, json={})
        if request.method == "DELETE":
            if doc["docstatus"] == 1:
                return httpx.Response(417, json={})
            del self.docs[doctype][name or ""]
            return _ok({"message": "ok"})
        patch = json.loads(request.content)
        if patch.pop("modified", None) != doc["modified"]:
            return httpx.Response(417, json={})
        doc.update(patch)
        doc["modified"] = str(next(self.seq) + 1000)
        return _ok({"data": doc})

    def _list(self, doctype: str, filters: list) -> list[dict]:
        if doctype == "Custom Field":
            return [f for f in self.custom_fields if f["fieldname"].startswith("fieldsure")]
        if doctype == "Property Setter":
            return [{"value": "1"}]
        if doctype == "Bin":
            return [{"actual_qty": 5000, "reserved_qty": 0}]
        rows = list(self.docs.get(doctype, {}).values())
        for field_, op, value in filters:
            if op == "=":
                rows = [r for r in rows if r.get(field_) == value]
            elif op == "like":
                rows = [r for r in rows if str(r.get(field_, "")).startswith(value.rstrip("%"))]
        return rows


def _ok(body: dict) -> httpx.Response:
    return httpx.Response(200, json=body)


def by_id(checks: list[live_gate.Check]) -> dict[str, live_gate.Check]:
    return {c.id: c for c in checks}


def test_fake_target_passes_every_check_and_cleans_up() -> None:
    checks = live_gate.run(live_gate.fake_target(), write=False, run_id="t1")
    got = by_id(checks)
    assert [c.id for c in checks if c.status == FAIL] == []
    for cid in ("A1", "A2", "E03", "E06a", "A3", "A4", "E05", "CLEAN"):
        assert got[cid].status == PASS, got[cid]


def test_a_broken_adapter_is_reported_as_fail() -> None:
    target = live_gate.fake_target()
    adapter = target.adapter
    assert isinstance(adapter, live_gate.FakeErpAdapter)
    original = adapter.release_quantity

    def sloppy(*args, **kwargs):  # type: ignore[no-untyped-def]
        original(*args, **kwargs)
        state = adapter.reservations[args[1].name]
        state["qty"] -= 1  # releases once too much

    adapter.release_quantity = sloppy  # type: ignore[method-assign]
    got = by_id(live_gate.run(target, write=False, run_id="t2"))
    assert got["A3"].status == FAIL


def test_erpnext_dry_run_makes_only_reads_and_skips_the_write_checks() -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    checks = live_gate.run(target, write=False, run_id="t3")
    assert {m for m, _ in server.requests} == {"GET"}
    got = by_id(checks)
    assert got["P2"].status == PASS and got["P3"].status == PASS
    assert got["WRITE"].status == SKIP
    assert not any(server.docs[dt] for dt in server.docs)


def test_preflight_fails_when_a_custom_field_is_missing_or_not_unique() -> None:
    fields = [{"dt": "Quotation", "fieldname": "fieldsure_event_id", "unique": 0, "allow_on_submit": 0}]
    target = live_gate.erpnext_target("test-site", ENV, FakeFrappe(custom_fields=fields))
    got = by_id(live_gate.run(target, write=False, run_id="t4"))
    assert got["P2"].status == FAIL
    assert "Stock Reservation Entry.fieldsure_last_event_id" in got["P2"].detail


def test_erpnext_write_run_passes_through_the_real_adapter_and_cleans_up() -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    checks = live_gate.run(target, write=True, run_id="t5")
    got = by_id(checks)
    assert [c.id for c in checks if c.status == FAIL] == []
    for cid in ("A1", "A2", "E03", "E06a", "A3", "A4", "E05", "CLEAN"):
        assert got[cid].status == PASS, got[cid]
    assert not any(server.docs[dt] for dt in server.docs)  # nothing left behind


def test_cleanup_touches_only_records_with_its_own_prefix() -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    server.docs["Quotation"]["QTN-keep"] = {"name": "QTN-keep", "docstatus": 0, "modified": "1",
                                            "fieldsure_event_id": "OP-real:authorise:quotation"}
    live_gate.run(target, write=True, run_id="t6")
    assert list(server.docs["Quotation"]) == ["QTN-keep"]


def test_main_needs_a_label_and_does_not_print_credentials(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit, match="--label"):
        live_gate.main(["--target", "erpnext"], ENV)
    with pytest.raises(SystemExit, match="ERP_API_KEY"):
        live_gate.main(["--target", "erpnext", "--label", "x"], {"ERP_BASE_URL": "https://x.test"})
    assert live_gate.main([], ENV) == 0
    out = capsys.readouterr().out
    assert SECRET not in out and "key-value" not in out and "result: OK" in out


def _ids_env():
    return {**ENV, "ERP_COMPANY": "CoolServ"}


def _fetcher(lists):
    return lambda doctype: lists[doctype]


FULL = {"Item": ["PT-01", "EV-01", "RF-410A", "PT-S", "PT-D"], "Customer": ["CL-01"],
        "Serial No": ["VRF-02", "VRF-05"], "Warehouse": ["V-17 - CS", "DEPOT-MADHAPUR - CS"],
        "Company": ["CoolServ"]}


def test_id_preflight_is_clean_when_ids_match():
    rows = live_gate.id_preflight(_fetcher(FULL), live_gate.fieldsure_ids(_ids_env()))
    assert rows == []
    assert "All FieldSure ids exist" in live_gate.render_ids(rows)


def test_id_preflight_lists_missing_and_extra_ids():
    lists = {**FULL, "Item": ["PT-01", "RF-410A", "OLD-9"], "Customer": []}
    rows = live_gate.id_preflight(_fetcher(lists), live_gate.fieldsure_ids(_ids_env()))
    assert ("Part", "EV-01", "MISSING") in rows and ("Part", "OLD-9", "EXTRA") in rows
    assert ("Client", "CL-01", "MISSING") in rows
    text = live_gate.render_ids(rows)
    assert "MISSING" in text and "EXTRA" in text


def test_ids_command_is_read_only_and_exits_non_zero_when_missing(capsys):
    seen = []

    def handler(request):
        seen.append(request.method)
        doctype = request.url.path.rsplit("/", 1)[-1].replace("%20", " ")
        return httpx.Response(200, json={"data": [{"name": n} for n in FULL.get(doctype, [])
                                                  if n != "VRF-05"]})

    code = live_gate.ids_main(["--label", "t"], _ids_env(), httpx.MockTransport(handler))
    assert code == 1 and set(seen) == {"GET"}
    assert "VRF-05" in capsys.readouterr().out
