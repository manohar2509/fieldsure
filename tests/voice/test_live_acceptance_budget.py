"""Offline checks of the live acceptance meter; never opens a provider connection."""
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from google.adk.models.google_llm import Gemini

from eval.rehearsal.budget import Budget, BudgetExceeded
from services.core.voice.platform.gcp.live import make_live_model


def test_budget_requires_existing_valid_ledger(tmp_path):
    path = tmp_path / "ledger.json"
    budget = Budget(str(path), 54)
    with pytest.raises(FileNotFoundError):
        budget.spend_run()
    path.write_text('{"runs":48,"audio_s":0}')
    assert budget.spend_run() == 49
    budget.add_audio(2.5)
    assert budget.summary() == {"runs": 49, "audio_s": 2.5}
    path.write_text('{"runs":54,"audio_s":0}')
    with pytest.raises(BudgetExceeded):
        budget.spend_run()
    assert json.loads(path.read_text())["runs"] == 54
    path.write_text('{"runs": "bad", "audio_s":0}')
    with pytest.raises(ValueError):
        budget.spend_run()


@pytest.mark.asyncio
async def test_meter_runs_before_every_provider_attempt(monkeypatch):
    sequence = []

    @asynccontextmanager
    async def fake_connect(self, request):
        sequence.append("provider")
        yield "connection"

    monkeypatch.setattr(Gemini, "connect", fake_connect)
    model = make_live_model("fake", before_connect=lambda resumed: sequence.append(resumed))
    request = SimpleNamespace(live_connect_config=SimpleNamespace(
        session_resumption=SimpleNamespace(handle="not-a-real-handle")))
    for _ in range(2):
        async with model.connect(request) as connection:
            assert connection == "connection"
    assert sequence == [True, "provider", True, "provider"]

    def reject(resumed):
        raise BudgetExceeded("cap")

    model = make_live_model("fake", before_connect=reject)
    with pytest.raises(BudgetExceeded):
        async with model.connect(request):
            pytest.fail("must not connect")
    assert sequence == [True, "provider", True, "provider"]


def test_budget_concurrent_reservations_never_exceed_cap(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "ledger.json"
    path.write_text('{"runs":48,"audio_s":0}')
    budget = Budget(str(path), 54)

    def reserve(_):
        try:
            return budget.spend_run()
        except BudgetExceeded:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        accepted = [n for n in pool.map(reserve, range(20)) if n is not None]
    assert sorted(accepted) == list(range(49, 55))
    assert budget.used() == 54
