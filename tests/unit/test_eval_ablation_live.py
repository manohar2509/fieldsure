"""The live arm's budget, tool surface and table, with a fake model. Nothing calls Gemini."""

import json

import pytest

from eval import ablation
from eval.ablation_live import (
    LIVE_SCENARIOS,
    BudgetExhausted,
    CallBudget,
    GeminiModel,
    LiveCell,
    live_table,
)


def test_budget_counts_persist_and_refuse_past_the_cap(tmp_path):
    path = tmp_path / "b.json"
    budget = CallBudget(path, cap=2)
    assert budget.used == 0
    budget.spend()
    budget.spend()
    assert json.loads(path.read_text()) == {"used": 2}
    with pytest.raises(BudgetExhausted):
        budget.spend()
    assert CallBudget(path, cap=2).used == 2
    assert CallBudget(path, cap=2).remaining == 0


def test_an_api_key_in_the_environment_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    with pytest.raises(RuntimeError):
        GeminiModel(CallBudget(tmp_path / "b.json"))


def test_the_live_flag_is_opt_in(monkeypatch):
    called = []
    monkeypatch.setattr("eval.ablation_live.run_cli", lambda *a: called.append(a) or 0)
    monkeypatch.setattr(ablation, "throwaway_database", lambda url: pytest.fail("no db"))
    assert ablation.main(["--live", "--admin-url", "postgresql://x/postgres"]) == 0
    assert called


def test_table_shows_tried_and_failed():
    results = {LIVE_SCENARIOS[0].key: {"direct": LiveCell(3, 2, 3), "governed": LiveCell(3, 0, 1)}}
    assert "3/3 tried, 2/3 failed | 1/3 tried, 0/3 failed" in live_table(results)
