"""The live acceptance script, run against the fake adapter and a small in-memory Frappe server.

No network. The in-memory server only imitates the parts of the Frappe REST API the script uses:
unique `fieldsure_event_id`, `modified` checks on update, filters, delete.
"""
import collections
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
       "ERP_COMPANY": "CoolServ", "ERP_COST_CENTER": "Main - CS", "ERP_INCOME_ACCOUNT": "Service - CS",
       "ERP_DEBIT_TO": "Debtors - CS",
       "ERP_RESERVATION_BINDINGS_JSON": json.dumps(BINDINGS),
       "ERP_WAREHOUSE_MAP_JSON": json.dumps({"V-17": "V-17 - CS", "DEPOT-MADHAPUR": "DEPOT-MADHAPUR - CS"})}


class FakeFrappe(httpx.BaseTransport):
    def __init__(self, *, custom_fields: list[dict] | None = None) -> None:
        self.docs: dict[str, dict[str, dict]] = collections.defaultdict(dict)
        self.forbidden: set[str] = set()  # path fragments answered with 403 (a key without admin roles)
        self.reserved_editable = 1
        self.deleted: list[str] = []
        self.undeletable: set[tuple[str, str]] = set()
        self.refuse_invoices = False  # imitates a site that refuses invoices (no GST or account set up)
        self.leave_stock_reserved = False  # imitates an ERP that ignores the reservation release
        self.seq = itertools.count(1)
        self.requests: list[tuple[str, str]] = []
        self.custom_fields = custom_fields if custom_fields is not None else [
            {"dt": dt, "fieldname": fn, "unique": int(fn == "fieldsure_event_id"), "allow_on_submit": int(fn != "fieldsure_event_id")}
            for dt in ("Stock Reservation Entry", "Quotation") for fn in ("fieldsure_event_id", "fieldsure_last_event_id")
        ] + [{"dt": dt, "fieldname": "fieldsure_event_id", "unique": 1, "allow_on_submit": 0}
             for dt in ("Maintenance Visit", "Sales Order", "Stock Entry", "Sales Invoice")]

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path))
        path = unquote(request.url.path)
        params = dict(request.url.params)
        if any(frag in path for frag in self.forbidden):
            return httpx.Response(403, json={})
        if path.endswith("getdoctype"):
            dt = params["doctype"]
            fields = [{"fieldname": f["fieldname"], "unique": f["unique"], "allow_on_submit": f["allow_on_submit"]}
                      for f in self.custom_fields if f["dt"] == dt] + [{"fieldname": "name"}]
            if dt == "Stock Reservation Entry":
                fields.append({"fieldname": "reserved_qty", "allow_on_submit": self.reserved_editable})
            return _ok({"docs": [{"name": dt, "fields": fields}]})
        if path.endswith("get_versions"):
            return _ok({"message": {"frappe": {"version": "15.1.0"}, "erpnext": {"version": "15.2.0"}}})
        parts = path.removeprefix("/api/resource/").split("/")
        doctype, name = parts[0], parts[1] if len(parts) > 1 else None
        if request.method == "GET" and name is None:
            return _ok({"data": self._list(doctype, json.loads(params.get("filters", "[]")))})
        if request.method == "GET":
            doc = self.docs.get(doctype, {}).get(name or "")
            return _ok({"data": doc}) if doc else httpx.Response(404, json={})
        if request.method == "POST" and path.endswith("frappe.client.cancel"):
            body = json.loads(request.content)
            self.docs[body["doctype"]][body["name"]]["docstatus"] = 2
            return _ok({"message": "ok"})
        if request.method == "POST":
            body = json.loads(request.content)
            refused = self._refuse(doctype, body)
            if refused:
                return refused
            if any(d.get("fieldsure_event_id") == body["fieldsure_event_id"] for d in self.docs[doctype].values()):
                return httpx.Response(409, json={})
            new = f"{doctype[:3].upper()}-{next(self.seq)}"
            doc = {"name": new, "docstatus": 0, "modified": "1", **body}
            for n, item in enumerate(doc.get("items", []), 1):
                item.setdefault("name", f"{new}-row{n}")
                item.setdefault("stock_uom", "Gram")
            if doctype == "Sales Invoice":
                doc["grand_total"] = sum(float(i["qty"]) * float(i["rate"]) for i in doc["items"])
            self.docs[doctype][new] = doc
            return _ok({"data": doc})
        doc = self.docs[doctype].get(name or "")
        if doc is None:
            return httpx.Response(404, json={})
        if request.method == "DELETE":
            if doc["docstatus"] == 1 or (doctype, name) in self.undeletable:
                return httpx.Response(417, json={})
            self.deleted.append(doctype)
            del self.docs[doctype][name or ""]
            return _ok({"message": "ok"})
        patch = json.loads(request.content)
        if patch.pop("modified", None) != doc["modified"]:
            return httpx.Response(417, json={})
        if not (self.leave_stock_reserved and ":co:" in str(doc.get("fieldsure_event_id"))):
            doc.update(patch)
        doc["modified"] = str(next(self.seq) + 1000)
        return _ok({"data": doc})

    def _refuse(self, doctype: str, body: dict) -> httpx.Response | None:
        if doctype == "Sales Invoice":
            if self.refuse_invoices:
                return httpx.Response(417, json={"exc_type": "ValidationError"})
            if body.get("is_return"):
                original = next((d for d in self.docs[doctype].values() if d["name"] == body["return_against"]), None)
                credited = sum(-d["grand_total"] for d in self.docs[doctype].values()
                               if d.get("return_against") == body["return_against"])
                new = -sum(float(i["qty"]) * float(i["rate"]) for i in body["items"])
                if original is None or credited + new > original["grand_total"] + 1e-9:
                    return httpx.Response(417, json={"exc_type": "ValidationError"})
        return None

    def _bin(self, filters: list) -> list[dict]:
        item = next(f[2] for f in filters if f[0] == "item_code")
        item = item[0] if isinstance(item, list) else item
        named = next((f[2] for f in filters if f[0] == "warehouse"), None)
        rows = []
        for wh in ([named] if named else ["V-17 - CS", "DEPOT-MADHAPUR - CS"]):
            held = sum(r["reserved_qty"] for r in self.docs["Stock Reservation Entry"].values()
                       if r.get("item_code") == item and r.get("warehouse") == wh
                       and r["docstatus"] == 1 and not r.get("consumed"))
            rows.append({"item_code": item, "warehouse": wh, "actual_qty": 5000, "reserved_qty": 0,
                         "reserved_stock": held})
        return rows

    def _list(self, doctype: str, filters: list) -> list[dict]:
        if doctype == "Custom Field":
            return [f for f in self.custom_fields if str(f["fieldname"]).startswith("fieldsure")]
        if doctype == "Property Setter":
            return [{"value": "1"}]
        if doctype == "Bin":
            return self._bin(filters)
        rows = list(self.docs.get(doctype, {}).values())
        for field_, op, value in filters:
            if op == "=":
                rows = [r for r in rows if r.get(field_) == value]
            elif op == "like":
                rows = [r for r in rows if str(r.get(field_, "")).startswith(value.rstrip("%"))]
            elif op == "in":
                rows = [r for r in rows if r.get(field_) in value]
        return rows


def _ok(body: dict) -> httpx.Response:
    return httpx.Response(200, json=body)


def _only_cancelled_invoices_and_stock_entries_left(server: "FakeFrappe") -> bool:
    for dt, docs in server.docs.items():
        if dt in ("Sales Invoice", "Stock Entry"):
            if any(d["docstatus"] != 2 for d in docs.values()):
                return False
        elif docs:
            return False
    return True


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

    def sloppy(*args, **kwargs):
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
    assert _only_cancelled_invoices_and_stock_entries_left(server)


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


# ----------------------------------------------------------------------------------------------
# Step 3: Sales Order, completion, credit notes, guards

NEW_IDS = ("S1", "S2", "S3", "S4", "C1", "C2", "C3", "C4", "C5", "C6", "C7", "T1", "T2", "T3", "T4")


def _erp_run(server: FakeFrappe | None = None, **kwargs):
    server = server or FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    return server, by_id(live_gate.run(target, write=True, run_id="t9", **kwargs))


def test_fake_target_passes_the_sales_order_and_completion_checks() -> None:
    got = by_id(live_gate.run(live_gate.fake_target(), write=False, run_id="t7"))
    for cid in NEW_IDS + ("CLEAN",):
        assert got[cid].status == PASS, got[cid]
    assert "left 0" in got["CLEAN"].detail


def test_erpnext_run_passes_new_checks_and_removes_everything_in_dependency_order() -> None:
    server, got = _erp_run()
    for cid in NEW_IDS + ("CLEAN",):
        assert got[cid].status == PASS, got[cid]
    assert _only_cancelled_invoices_and_stock_entries_left(server)
    assert "5 cancelled Sales Invoices and Stock Entries stay" in got["CLEAN"].detail
    assert len(got["CLEAN"].records) == 5  # invoice, credit note and three stock entries stay, named
    order = list(server.deleted)
    first = {dt: order.index(dt) for dt in set(order)}
    chain = ["Stock Reservation Entry", "Quotation", "Maintenance Visit", "Sales Order"]
    assert [first[d] for d in chain] == sorted(first[d] for d in chain)
    assert "Sales Order" in order
    assert "Sales Invoice" not in order and "Stock Entry" not in order  # cancelled, never deleted


def test_only_runs_one_group() -> None:
    _, got = _erp_run(groups=("sales-order",))
    assert {"S1", "S2", "S3", "S4", "CLEAN"} <= set(got) and not {"A1", "C1"} & set(got)
    _, got = _erp_run(groups=("completion",))
    assert {"C1", "C7"} <= set(got) and not {"A1", "S1"} & set(got)


def test_stock_not_consumed_by_the_issue_is_reported() -> None:
    server = FakeFrappe()
    server.leave_stock_reserved = True
    _, got = _erp_run(server)
    assert got["C2"].status == FAIL and "after release and issue" in got["C2"].detail
    assert got["CLEAN"].status == PASS


def test_invoice_refused_by_the_erp_is_a_fail_with_the_refusal_and_cleanup_still_runs() -> None:
    server = FakeFrappe()
    server.refuse_invoices = True
    _, got = _erp_run(server)
    assert got["C3"].status == FAIL and "ErpRejected" in got["C3"].detail and "417" in got["C3"].detail
    assert "C4" not in got and got["CLEAN"].status == PASS


def test_a_second_credit_note_the_erp_accepts_is_a_fail() -> None:
    target = live_gate.fake_target()
    adapter = target.adapter
    original = adapter.create_credit_note
    adapter.create_credit_note = lambda eid, inv, amt, why: original(eid, inv, min(amt, 1), why)  # type: ignore[method-assign,assignment]
    got = by_id(live_gate.run(target, write=False, run_id="t8"))
    assert got["C5"].status == FAIL and "was accepted" in got["C5"].detail


def test_broken_lookups_and_duplicates_are_fails() -> None:
    target = live_gate.fake_target()
    adapter = target.adapter
    counter = iter(range(100))
    adapter.ensure_sales_order = lambda *a, **k: live_gate.ErpRef("Sales Order", f"SO-{next(counter)}")  # type: ignore[attr-defined]
    got = by_id(live_gate.run(target, write=False, run_id="t10"))
    assert got["S2"].status == FAIL
    target = live_gate.fake_target()
    target.adapter.find_by_event_id = lambda eid: live_gate.ErpRef("Quotation", "X")  # type: ignore[method-assign,assignment]
    got = by_id(live_gate.run(target, write=False, run_id="t11", groups=("completion",)))
    assert got["C6"].status == FAIL and got["C7"].status == FAIL


def test_reserved_stock_that_does_not_move_is_a_fail() -> None:
    target = live_gate.fake_target()
    target.probe.bin_reserved = lambda part, wh: 0  # type: ignore[method-assign,assignment]
    got = by_id(live_gate.run(target, write=False, run_id="t12"))
    assert got["S3"].status == FAIL and got["C1"].status == FAIL


def test_a_wrong_credit_note_total_is_a_fail() -> None:
    target = live_gate.fake_target()
    target.probe.invoice = lambda ref: (1, 5, True)  # type: ignore[method-assign]
    got = by_id(live_gate.run(target, write=False, run_id="t13"))
    assert got["C4"].status == FAIL


def test_cleanup_failure_is_reported_and_names_what_is_left() -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    probe = target.probe
    original = probe.cleanup

    def stuck(prefix: str) -> int:
        server.undeletable |= {("Sales Order", n) for n in server.docs["Sales Order"]}
        return original(prefix)

    probe.cleanup = stuck  # type: ignore[method-assign]
    got = by_id(live_gate.run(target, write=True, run_id="t14", groups=("base", "sales-order")))
    assert got["CLEAN"].status == FAIL and "still in the ERP" in got["CLEAN"].detail


def test_a_billed_sales_order_that_cannot_be_deleted_is_kept_cancelled_not_a_failure() -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    probe = target.probe
    original = probe.cleanup

    def stuck(prefix: str) -> int:
        server.undeletable |= {("Sales Order", n) for n in server.docs["Sales Order"]}
        return original(prefix)

    probe.cleanup = stuck  # type: ignore[method-assign]
    got = by_id(live_gate.run(target, write=True, run_id="t15", groups=("completion",)))
    assert got["CLEAN"].status == PASS


def test_the_record_cap_stops_a_run_before_it_creates_anything(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(live_gate, "MAX_RECORDS", 3)
    server, got = _erp_run()
    assert got["CAP"].status == FAIL and "A1" not in got
    assert not any(server.docs[dt] for dt in server.docs)


def test_the_default_plan_fits_under_the_cap() -> None:
    assert len(live_gate.planned_records("x", live_gate.GROUPS)) <= live_gate.MAX_RECORDS


def test_dry_run_prints_what_it_would_create_and_delete(capsys: pytest.CaptureFixture[str]) -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    checks = live_gate.run(target, write=False, run_id="t15")
    text = live_gate.render(checks, "test", "t15")
    assert "would create Sales Order <- WORKORDER:LIVEGATE-t15-SO:sales_order" in text
    assert "would create Sales Invoice (credit note)" in text and "would delete every record" in text
    assert {m for m, _ in server.requests} == {"GET"}


def test_preflight_fails_when_the_sales_order_field_is_missing() -> None:
    fields = [f for f in FakeFrappe().custom_fields if f["dt"] != "Sales Order"]
    got = by_id(live_gate.run(live_gate.erpnext_target("t", ENV, FakeFrappe(custom_fields=fields)), write=False, run_id="t16"))
    assert got["P2"].status == FAIL and "Sales Order.fieldsure_event_id" in got["P2"].detail


LIVE_ENV = {**ENV, "ERP_BASE_URL": "https://erpnext-fieldsure.m.frappe.cloud"}


@pytest.mark.parametrize("argv, env, message", [
    (["--target", "erpnext", "--label", "live-erpnext-fieldsure", "--write"], LIVE_ENV, "--i-have-owner-approval"),
    (["--target", "erpnext", "--label", "live-cloud", "--write", "--i-have-owner-approval"], LIVE_ENV, "must name the site"),
    (["--target", "erpnext", "--label", "live-erpnext-fieldsure", "--write", "--i-have-owner-approval"],
     {k: v for k, v in LIVE_ENV.items() if k != "ERP_DEBIT_TO"}, "ERP_DEBIT_TO"),
    (["--target", "erpnext", "--label", "x", "--write", "--only", "completion"],
     {k: v for k, v in ENV.items() if k != "ERP_COST_CENTER"} | {"ERP_BASE_URL": "http://localhost:8080"}, "ERP_COST_CENTER"),
])
def test_write_guards_refuse(argv: list[str], env: dict[str, str], message: str) -> None:
    with pytest.raises(SystemExit, match=message):
        live_gate.main(argv, env)


def test_write_guards_allow_local_and_approved_named_sites() -> None:
    kw = {"approved": False, "env": ENV, "groups": live_gate.GROUPS}
    live_gate.check_write_allowed(host="localhost", label="local", **kw)  # type: ignore[arg-type]
    live_gate.check_write_allowed(host="127.0.0.1", label="local", **kw)  # type: ignore[arg-type]
    kw["approved"] = True
    live_gate.check_write_allowed(host="erpnext-fieldsure.m.frappe.cloud", label="live-erpnext-fieldsure", **kw)  # type: ignore[arg-type]
    with pytest.raises(SystemExit):
        live_gate.check_write_allowed(host="localhost.evil.test", label="x", approved=False, env=ENV, groups=live_gate.GROUPS)


def test_only_flag_works_on_the_default_fake_target(capsys: pytest.CaptureFixture[str]) -> None:
    # the fake target needs no site and no approval
    assert live_gate.main(["--only", "completion"], ENV) == 0


# ----------------------------------------------------------------------------------------------
# Preflight with an integration user that cannot read Custom Field or Property Setter


def _pre(server: FakeFrappe) -> dict[str, live_gate.Check]:
    return by_id(live_gate.run(live_gate.erpnext_target("t", ENV, server), write=False, run_id="p1"))


def test_preflight_falls_back_to_doctype_metadata_when_custom_field_is_403() -> None:
    server = FakeFrappe()
    server.forbidden = {"Custom Field", "Property Setter"}
    got = _pre(server)
    assert "P0" not in got
    assert got["P2"].status == PASS and "getdoctype" in got["P2"].detail
    assert got["P3"].status == PASS and "getdoctype" in got["P3"].detail
    assert {m for m, _ in server.requests} == {"GET"}


def test_metadata_path_still_fails_on_a_missing_unique_flag_or_missing_field() -> None:
    server = FakeFrappe()
    server.forbidden = {"Custom Field", "Property Setter"}
    for f in server.custom_fields:
        if f["dt"] == "Sales Order":
            f["unique"] = 0
    server.custom_fields = [f for f in server.custom_fields if not (f["dt"] == "Quotation" and f["fieldname"] == "fieldsure_last_event_id")]
    got = _pre(server)
    assert got["P2"].status == FAIL
    assert "Sales Order.fieldsure_event_id not unique" in got["P2"].detail
    assert "Quotation.fieldsure_last_event_id" in got["P2"].detail


def test_metadata_path_reports_reserved_qty_not_editable_as_fail() -> None:
    server = FakeFrappe()
    server.forbidden = {"Custom Field", "Property Setter"}
    server.reserved_editable = 0
    assert _pre(server)["P3"].status == FAIL


def test_property_setter_403_alone_uses_metadata_for_p3_only() -> None:
    server = FakeFrappe()
    server.forbidden = {"Property Setter"}
    got = _pre(server)
    assert got["P2"].status == PASS and "Custom Field list" in got["P2"].detail
    assert got["P3"].status == PASS and "getdoctype" in got["P3"].detail


def test_admin_key_keeps_the_old_path() -> None:
    got = _pre(FakeFrappe())
    assert "Custom Field and Property Setter lists" in got["P2"].detail


def test_a_403_on_getdoctype_fails_with_a_clear_message() -> None:
    server = FakeFrappe()
    server.forbidden = {"Custom Field", "getdoctype"}
    got = _pre(server)
    assert got["P0"].status == FAIL and "HTTP 403" in got["P0"].detail and "Stock User" in got["P0"].detail
    assert "P2" not in got


def test_other_http_errors_on_custom_field_are_not_hidden_by_the_fallback() -> None:
    server = FakeFrappe()
    original = server.handle_request

    def broken(request: httpx.Request) -> httpx.Response:
        if "Custom Field" in request.url.path:
            return httpx.Response(500, json={})
        return original(request)

    server.handle_request = broken  # type: ignore[method-assign]
    assert _pre(server)["P0"].status == FAIL


def test_dry_run_warns_that_the_completion_group_adds_permanent_records() -> None:
    target = live_gate.erpnext_target("test-site", ENV, FakeFrappe())
    got = by_id(live_gate.run(target, write=False, run_id="w1", groups=("completion",)))
    assert "3 Sales Invoices and 1 Stock Entry per run" in got["WRITE"].detail
    got = by_id(live_gate.run(target, write=False, run_id="w2", groups=("base",)))
    assert "Stock Entry per run" not in got["WRITE"].detail


def test_pickup_group_alone_checks_the_transfer_and_names_its_permanent_records() -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    dry = by_id(live_gate.run(target, write=False, run_id="u1", groups=("pickup",)))
    assert "moves 1 unit of stock" in dry["WRITE"].detail
    got = by_id(live_gate.run(target, write=True, run_id="u2", groups=("pickup",)))
    assert [cid for cid in ("T1", "T2", "T3", "T4", "CLEAN") if got[cid].status != PASS] == []
    assert not {"A1", "S1", "C1"} & set(got)


def test_procurement_group_creates_finds_reads_and_cancels_a_request_then_cleans_up() -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    dry = by_id(live_gate.run(target, write=False, run_id="m1", groups=("procurement",)))
    assert "would create Material Request <- LIVEGATE-m1:mr:procurement:1" in str(dry["WRITE"].records)
    assert not server.docs["Material Request"]
    got = by_id(live_gate.run(target, write=True, run_id="m2", groups=("procurement",)))
    assert [cid for cid in ("M1", "M2", "M3", "M4", "CLEAN") if got[cid].status != PASS] == []
    assert not server.docs["Material Request"]


def test_a_site_without_the_marker_on_material_request_still_cleans_up_the_other_groups() -> None:
    server = FakeFrappe()
    inner = server.handle_request

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and unquote(request.url.path) == "/api/resource/Material Request":
            return httpx.Response(417, json={})
        return inner(request)

    server.handle_request = handle  # type: ignore[method-assign]
    target = live_gate.erpnext_target("test-site", ENV, server)
    got = by_id(live_gate.run(target, write=True, run_id="m3", groups=("pickup",)))
    assert got["CLEAN"].status == PASS


def test_invoice_review_group_is_opt_in_and_never_in_a_default_run() -> None:
    assert "invoice-review" not in live_gate.GROUPS and "invoice-review" in live_gate.OPT_IN_GROUPS
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    default = by_id(live_gate.run(target, write=False, run_id="i0"))
    assert "Sales Invoice (draft" not in str(default["WRITE"].records)


def test_invoice_review_dry_run_on_erpnext_writes_nothing_and_warns() -> None:
    server = FakeFrappe()
    target = live_gate.erpnext_target("test-site", ENV, server)
    dry = by_id(live_gate.run(target, write=False, run_id="i1", groups=("invoice-review",)))
    assert "would create Sales Invoice (draft, then submitted) <- LIVEGATE-i1:ir:invoice" in str(
        dry["WRITE"].records)
    assert "1 submitted Sales Invoice with a GST tax row" in dry["WRITE"].detail
    assert not server.docs["Sales Invoice"] and not server.docs["Sales Order"]
    assert all(method == "GET" for method, _ in server.requests)


def test_invoice_review_write_needs_the_gst_account_in_the_environment() -> None:
    with pytest.raises(SystemExit, match="ERP_GST_ACCOUNT"):
        live_gate.check_write_allowed(host="localhost", label="x", approved=False, env=ENV,
                                      groups=("invoice-review",))
    live_gate.check_write_allowed(host="localhost", label="x", approved=False,
                                  env={**ENV, "ERP_GST_ACCOUNT": "Output Tax GST - CS"},
                                  groups=("invoice-review",))


def test_invoice_review_group_passes_on_the_fake_target() -> None:
    got = by_id(live_gate.run(live_gate.fake_target(), write=True, run_id="i2",
                              groups=("invoice-review",)))
    assert [cid for cid in ("I1", "I2", "I3", "I4") if got[cid].status != PASS] == []
