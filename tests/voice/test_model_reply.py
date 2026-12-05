"""The smaller copy of a tool reply that the model sees keeps what it needs and drops the rest."""
from services.core.voice.model_reply import compact

ALLOWED = ["get_job_context", "apply_draft_patch"]
PATCH = {
    "ok": True, "draft_id": "d1", "version": 3, "canonical_hash": "ab" * 32,
    "lines": [{"part_id": "RF-410A", "qty": 2000, "warehouse_id": "V-17", "billable": True,
               "coverage": "excluded", "rate_paise": 320, "amount_paise": 640000}],
    "changed": True, "superseded_approvals": 0, "phase": "DRAFTING", "allowed_tools": ALLOWED,
    "cancellation": None, "remaining_total_paise": None,
}


def test_an_empty_fitted_catalogue_is_kept_instead_of_falling_back_to_other_parts():
    assert compact({"ok": True, "fitted_parts": []}, None) == {"ok": True, "fitted_parts": []}


def test_a_patch_reply_keeps_version_phase_and_plain_lines_and_drops_money_and_hash():
    out = compact(PATCH, None)
    assert out["version"] == 3 and out["phase"] == "DRAFTING" and out["allowed_tools"] == ALLOWED
    assert out["lines"] == [{"part_id": "RF-410A", "qty": 2000, "warehouse_id": "V-17",
                             "coverage": "excluded"}]
    text = str(out)
    for gone in ("paise", "canonical_hash", "draft_id", "billable", "cancellation"):
        assert gone not in text


def test_a_no_op_patch_and_a_voided_approval_stay_visible():
    out = compact({**PATCH, "changed": False, "superseded_approvals": 1}, None)
    assert out["changed"] is False and out["superseded_approvals"] == 1


def test_allowed_tools_is_repeated_only_when_it_changed():
    assert "allowed_tools" not in compact(PATCH, ALLOWED)
    assert compact(PATCH, ["get_job_context"])["allowed_tools"] == ALLOWED


def test_an_error_always_carries_allowed_tools_and_every_field():
    err = {"ok": False, "code": "STALE_VERSION", "message": "old", "current_version": 4,
           "phase": "DRAFTING", "allowed_tools": ALLOWED}
    assert compact(err, ALLOWED) == err


def test_read_back_and_say_aloud_text_are_copied_exactly():
    text = 'Final: 2 kg R410A gas, charged. "haan confirm" boliye.'
    out = compact({"ok": True, "version": 2, "canonical_hash": "x", "readback_text": text,
                   "phase": "READING_BACK", "allowed_tools": ALLOWED}, ALLOWED)
    assert out["readback_text"] == text
    spoken = "Pressure transducer 19 din pehle badla tha."
    out = compact({"ok": True, "version": 1, "needs_manager": False, "say_aloud": spoken,
                   "findings": []}, None)
    assert out["say_aloud"] == spoken and out["needs_manager"] is False


def test_validate_keeps_stock_options_and_blocks_and_drops_coverage_notes_and_what_was_said():
    findings = [
        {"rule": "R04", "severity": "info", "code": None, "message": "PT-01: covered",
         "options": []},
        {"rule": "R06", "severity": "warn", "code": "REPEAT_REPAIR", "message": "again",
         "options": []},
        {"rule": "R07", "severity": "block", "code": "INSUFFICIENT_STOCK",
         "message": "Choose an available source for PT-01", "options": ["PT-01@DEPOT"]},
    ]
    out = compact({"ok": True, "version": 1, "findings": findings, "total_paise": 5,
                   "needs_manager": True, "say_aloud": "said"}, None)
    assert out["findings"] == [{"severity": "block", "options": ["PT-01@DEPOT"],
                                "message": "Choose an available source for PT-01"}]
    assert "total_paise" not in out and out["needs_manager"] is True
    kept = compact({"ok": True, "version": 1, "findings": findings, "needs_manager": True}, None)
    assert [f["message"] for f in kept["findings"]] == ["again",
                                                        "Choose an available source for PT-01"]


def test_job_context_keeps_the_ids_the_model_passes_back():
    ctx = {"ok": True, "work_order_id": "WO-1", "status": "authorised", "client_name": "X",
           "serial_no": "S", "contract_id": "C7", "tech_cap_paise": 1, "phase": "COMMITTED",
           "coverage": [{"part_id": "A", "covered": True}, {"part_id": "B", "covered": False}],
           "stock": [{"warehouse_id": "V-17", "warehouse_kind": "van", "part_id": "A",
                      "available": 5, "name": "Alpha", "unit": "pc"}],
           "work_order_version": 2, "source_operation_id": "OP-1", "draft_id": None,
           "reservation_lines": [{"part_id": "A", "qty": 1}], "allowed_tools": ALLOWED}
    out = compact(ctx, None)
    assert out["work_order_version"] == 2 and out["source_operation_id"] == "OP-1"
    assert out["reservation_lines"] == [{"part_id": "A", "qty": 1}]
    assert out["coverage"] == {"covered": ["A"], "not_covered": ["B"]}
    assert out["stock"] == ["A Alpha (pc): V-17 5"]
    assert "tech_cap_paise" not in out and "contract_id" not in out


def test_lean_schema_drops_titles_and_null_defaults_but_keeps_names_types_and_required():
    from services.core.voice.model_reply import lean_schema

    schema = {
        "title": "Params", "type": "object", "required": ["expected_version"],
        "properties": {
            "expected_version": {"title": "Expected Version", "type": "integer"},
            "notes": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None,
                      "title": "Notes", "description": "free text"},
            "title": {"type": "string", "title": "Title"},
        },
    }
    assert lean_schema(schema) == {
        "type": "object", "required": ["expected_version"],
        "properties": {"expected_version": {"type": "integer"},
                       "notes": {"type": "string", "description": "free text"},
                       "title": {"type": "string"}}}
