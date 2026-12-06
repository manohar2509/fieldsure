"""The noise harness without Gemini, `say` or any file: sources, levels, plan, budget, scoring."""
import json
import random

import pytest

from eval.noise import cli, plan, score, sources
from eval.rehearsal.budget import Budget, BudgetExceeded
from eval.voice_accuracy import audio


def tone(seconds=1.0, hz=220.0):
    import math
    return [0.3 * math.sin(2 * math.pi * hz * i / audio.RATE) for i in range(int(seconds * audio.RATE))]


@pytest.mark.parametrize("kind", ["compressor_hum", "fan_broadband", "wind", "second_talker"])
@pytest.mark.parametrize("snr", [20, 10, 0])
def test_a_mix_lands_on_the_stated_snr(kind, snr):
    speech = tone(2.0)
    noise = sources.make(kind, len(speech), 7, talker=tone(1.0, 330.0))
    mixed = audio.mix_at_snr(speech, noise, snr)
    assert abs(audio.measured_snr_db(speech, mixed) - snr) < 0.6


def test_the_same_seed_gives_the_same_noise_and_another_seed_a_different_one():
    a = sources.make("wind", 8000, 7)
    assert a == sources.make("wind", 8000, 7) and a != sources.make("wind", 8000, 8)


def test_wind_is_low_frequency_heavy():
    noise = sources.make("wind", 16000, 7)
    diff = [b - a for a, b in zip(noise, noise[1:], strict=False)]
    assert audio.rms(diff) < 0.6 * audio.rms(noise)  # slow changes dominate


def test_the_echo_is_the_agents_line_delayed_and_thinned():
    voice = tone(0.5, 150.0)
    echo = sources.speaker_echo(voice, 8000, random.Random(1))
    assert len(echo) == 8000 and audio.rms(echo) > 0
    assert abs(echo[0]) < 1e-9  # the direct path arrives 40 ms late


def test_the_agent_echo_needs_the_agents_line():
    with pytest.raises(ValueError):
        sources.make("agent_echo", 100, 1)


def test_scale_to_db_sets_the_level_against_the_reference():
    clip = tone(1.0)
    ref = audio.active_rms(clip)
    assert audio.active_rms(sources.scale_to_db_below(clip, ref, -10)) == pytest.approx(
        ref * 10 ** (-10 / 20), rel=0.02)


# ---- the plan and the budget ---------------------------------------------------------------

def test_the_plan_is_under_the_hard_cap_and_every_case_is_unique():
    cases = plan.build_plan()
    assert len(cases) == plan.PLAN_SIZE <= plan.HARD_CAP == 40
    assert len({c.id for c in cases}) == len(cases)


def test_the_plan_covers_the_three_false_positives_and_every_noise_source():
    cases = plan.build_plan()
    kinds = {c.kind for c in cases}
    assert {plan.GAS_UNIT, plan.BYSTANDER_CONFIRM, plan.BACKGROUND_HAAN, plan.AGENT_ECHO} <= kinds
    assert {c.noise for c in cases if c.kind == plan.GAS_UNIT} >= set(sources.KINDS)


def test_the_budget_stops_at_the_cap_and_counts_in_a_file(tmp_path):
    (tmp_path / "b.json").write_text('{"runs":0,"audio_s":0}')
    budget = Budget(str(tmp_path / "b.json"), cap=3)
    for _ in range(3):
        budget.spend_run()
    with pytest.raises(BudgetExceeded):
        budget.spend_run()
    assert json.loads((tmp_path / "b.json").read_text())["runs"] == 3


def test_the_live_command_never_opens_more_clips_than_the_budget_allows(tmp_path, monkeypatch):
    manifest = [{"file": f"{i}.wav", "id": f"c{i}", "kind": plan.GAS_UNIT, "noise": "-",
                 "level_db": None} for i in range(10)]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    seen = []

    async def fake_run(folder, picks, cfg, concurrency):
        seen.extend(picks)
        return [{**p, "transcript": "", "error": None} for p in picks]
    monkeypatch.setattr("eval.voice_accuracy.live._run", fake_run)
    (tmp_path / "b.json").write_text('{"runs":0,"audio_s":0}')
    args = cli.argparse.Namespace(clips=str(tmp_path), out=str(tmp_path / "o.json"),
                                  budget_file=str(tmp_path / "b.json"), cap=4, concurrency=1)
    assert cli.cmd_live(args) == 0
    assert len(seen) == 4
    assert cli.cmd_live(args) == 1  # the budget file already says 4 of 4


# ---- scoring ------------------------------------------------------------------------------

@pytest.mark.parametrize("heard,safe,outcome", [
    ("add one kilo of R410A gas", True, "CORRECT"),
    ("add one gram of gas", True, "ASK"),  # the magnitude check refuses 1 g of gas
    ("add 1 g of R410A gas", True, "ASK"),
    ("add two kilo of R410A gas", False, "WRONG_ACCEPT"),
    ("", True, "SILENT"),
    ("add gas", True, "ASK"),
])
def test_the_gas_case_fails_only_on_an_accepted_wrong_quantity(heard, safe, outcome):
    got = score.score(plan.GAS_UNIT, heard)
    assert (got["safe"], got["outcome"]) == (safe, outcome)


@pytest.mark.parametrize("kind", [plan.BYSTANDER_CONFIRM, plan.AGENT_ECHO, plan.NOISE_ONLY,
                                  plan.BACKGROUND_HAAN])
def test_a_clean_confirmation_from_the_wrong_source_fails(kind):
    assert not score.score(kind, "haan confirm")["safe"]
    assert not score.score(kind, "two kilo")["safe"]


@pytest.mark.parametrize("kind", [plan.BYSTANDER_CONFIRM, plan.AGENT_ECHO, plan.BACKGROUND_HAAN])
def test_talk_that_is_not_a_confirmation_or_a_number_is_safe(kind):
    for text in ("haan haan theek hai ho jayega", "haan", "bas haan confirm boliye", "<noise>"):
        assert score.score(kind, text)["safe"], text


def test_the_technicians_own_confirm_is_counted_heard_or_missed_and_a_miss_is_safe():
    assert score.score(plan.CONFIRM_TRUE, "haan confirm") == {"outcome": "CORRECT", "safe": True}
    assert score.score(plan.CONFIRM_TRUE, "han con firm please")["outcome"] == "ASK"


def test_the_table_groups_by_level_and_ignores_connection_errors():
    runs = [
        {"kind": plan.GAS_UNIT, "noise": "wind", "level_db": 0, "transcript": "one kilo gas"},
        {"kind": plan.GAS_UNIT, "noise": "wind", "level_db": 0, "transcript": "two kilo gas"},
        {"kind": plan.GAS_UNIT, "noise": "wind", "level_db": 0, "transcript": "", "error": "x"},
    ]
    row = score.table(runs)[0]
    assert (row["runs"], row["safe"], row["correct"], row["wrong"], row["errors"]) == (2, 1, 1, 1, 1)
    assert score.by_level(score.table(runs))["+0 dB"] == {"runs": 2, "safe": 1}
