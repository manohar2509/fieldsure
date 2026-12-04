"""The unit economics calculator, on made-up inputs. No Gemini, no network."""
from __future__ import annotations

import json

import pytest

from eval import unit_economics as ue

PRICES = {"text_in": 1.0, "audio_in": 2.0, "text_out": 10.0, "audio_out": 20.0}


def inputs() -> dict:
    return {
        "usd_inr": 100.0,
        "prices_usd_per_m_tokens": PRICES,
        "cloud_run": {"vcpu": 1.0, "gib": 0.5, "usd_per_vcpu_s": 0.001, "usd_per_gib_s": 0.002},
        "scenarios": {"one": {"tokens": {"prompt_text": 1_000_000}, "session_s": 100.0}},
        "time": {"manual_minutes": {"a": {"low": 5, "high": 10}, "b": {"low": 5, "high": 10}},
                 "fieldsure_minutes": {"low": 1, "high": 2}},
        "labour": {"loaded_inr_per_hour": 600.0},
        "scale": {"scenario": "one", "transactions_per_technician_per_day": 2, "working_days": 10,
                  "tiers": [{"technicians": 5, "fixed_monthly": [
                      {"name": "db", "usd_per_hour": 0.1}, {"name": "disk", "usd_per_month": 3.0}]}]},
    }


def test_token_cost_prices_each_modality_and_bills_thoughts_as_output_text() -> None:
    tokens = {"prompt_text": 1_000_000, "prompt_audio": 500_000, "output_text": 100_000,
              "output_audio": 50_000, "thoughts": 100_000}
    assert ue.token_cost_usd(tokens, PRICES) == pytest.approx(1 + 1 + 1 + 1 + 1)


def test_scenario_cost_adds_cloud_run_and_converts() -> None:
    c = ue.scenario_cost(inputs()["scenarios"]["one"], inputs())
    assert c["gemini_usd"] == pytest.approx(1.0)
    assert c["run_usd"] == pytest.approx(100 * (0.001 + 0.5 * 0.002))
    assert c["total_inr"] == pytest.approx((1.0 + 0.2) * 100)


def test_fixed_monthly_mixes_hourly_and_monthly_items() -> None:
    items = inputs()["scale"]["tiers"][0]["fixed_monthly"]
    assert ue.fixed_monthly_usd(items) == pytest.approx(0.1 * 730 + 3.0)


def test_minutes_saved_is_a_range_not_a_point() -> None:
    s = ue.minutes_saved(inputs())
    assert (s["manual_low"], s["manual_high"]) == (10, 20)
    assert (s["saved_low"], s["saved_high"]) == (8, 19)


def test_scale_row_numbers() -> None:
    (row,) = ue.scale_rows(inputs())
    assert row["transactions_per_month"] == 100
    assert row["cloud_inr"] == pytest.approx(100 * 120 + (73 + 3) * 100)
    assert row["labour_saved_low_inr"] == pytest.approx(100 * 8 * 10)
    assert row["break_even_minutes_per_txn"] == pytest.approx(row["cloud_inr"] / 100 / 10)


def test_a_saving_smaller_than_the_cost_gives_no_break_even() -> None:
    data = inputs()
    data["labour"]["loaded_inr_per_hour"] = 1.0
    (row,) = ue.scale_rows(data)
    assert row["break_even_txns_per_month_low"] == float("inf")
    assert row["net_low_inr"] < 0


def test_render_has_a_row_per_tier() -> None:
    text = ue.render(inputs())
    assert "| 5 |" in text and "| one |" in text


def _report() -> dict:
    return {"work_order": "WO-1", "beats": [
        {"name": "setup", "started_at": 100.0, "seconds": 0.0},
        {"name": "1 request", "started_at": 110.0, "seconds": 5.0},
        {"name": "cleanup", "started_at": 130.0, "seconds": 2.0}]}


def _record(work_order: str = "WO-1") -> dict:
    row = {"k": "usage", "prompt_text": 10, "prompt_audio": 2, "output_text": 1,
           "output_audio": 3, "thoughts": 4}
    return {"work_order_id": work_order, "sessions": [{"trace": [
        {"wall": 105.0, **row}, {"wall": 111.0, **row},
        {"wall": 112.0, "k": "tool", "name": "validate_draft"}, {"wall": 113.0, "k": "turn"},
        {"wall": 131.0, **row}]}]}


def test_beats_are_cut_by_start_time_and_other_work_orders_are_ignored() -> None:
    rows = ue.beat_tokens(_report(), [_record(), _record("WO-2")])
    assert [r["tokens"]["prompt_text"] for r in rows] == [10, 10, 10]
    assert rows[1]["tool_calls"] == 1 and rows[1]["turns"] == 1
    assert ue.sum_tokens(rows[:2])["thoughts"] == 8


def test_usage_lines_are_read_from_a_core_log(tmp_path) -> None:
    path = tmp_path / "core.log"
    path.write_text("INFO noise\nfieldsure.usage " + json.dumps(_record()) + "\n")
    assert ue.read_usage_records(str(path))[0]["work_order_id"] == "WO-1"


def test_main_table_prints_and_scenario_override_works(tmp_path, capsys) -> None:
    path = tmp_path / "in.json"
    data = inputs()
    data["scenarios"]["two"] = {"tokens": {"prompt_text": 2_000_000}, "session_s": 0}
    path.write_text(json.dumps(data))
    assert ue.main(["table", str(path), "--scenario", "two"]) == 0
    assert "| 5 |" in capsys.readouterr().out
