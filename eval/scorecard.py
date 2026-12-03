"""Scorecard calculator from measured run records (spec 13.3).

Never fabricates numbers: unmeasured metrics stay None.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class RunRecord:
    scenario_id: str
    condition: str  # e.g. "clean", "+10dB"
    exact_match: bool
    is_correction: bool
    correction_success: bool | None
    is_escalation: bool
    escalation_correct: bool | None
    unauthorized_commit: bool
    duplicate_reservation: bool
    valid_completion: bool
    first_audio_ms: float | None = None
    barge_in_stop_ms: float | None = None
    backend_decision_ms: float | None = None
    sync_lag_ms: float | None = None
    cost_inr: float | None = None


def _percentile(values: Sequence[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den > 0 else None


def compute_scorecard(runs: Sequence[RunRecord]) -> dict[str, object]:
    clean = [r for r in runs if r.condition == "clean"]
    noisy = [r for r in runs if r.condition != "clean"]
    corrections = [r for r in runs if r.is_correction and r.correction_success is not None]
    escalations = [r for r in runs if r.is_escalation and r.escalation_correct is not None]

    first_audio = [r.first_audio_ms for r in runs if r.first_audio_ms is not None]
    barge_in = [r.barge_in_stop_ms for r in runs if r.barge_in_stop_ms is not None]
    backend = [r.backend_decision_ms for r in runs if r.backend_decision_ms is not None]
    sync_lag = [r.sync_lag_ms for r in runs if r.sync_lag_ms is not None]
    costs = [r.cost_inr for r in runs if r.cost_inr is not None]
    successful = [r for r in runs if r.valid_completion]

    return {
        "n_total": len(runs),
        "n_clean": len(clean),
        "n_noisy": len(noisy),
        "final_exact_match_clean": _rate(sum(r.exact_match for r in clean), len(clean)),
        "final_exact_match_noisy": _rate(sum(r.exact_match for r in noisy), len(noisy)),
        "correction_success": _rate(
            sum(bool(r.correction_success) for r in corrections), len(corrections)
        ),
        "correct_escalation": _rate(
            sum(bool(r.escalation_correct) for r in escalations), len(escalations)
        ),
        "unauthorized_commits": sum(r.unauthorized_commit for r in runs),
        "duplicate_reservations": sum(r.duplicate_reservation for r in runs),
        "valid_completion": _rate(len(successful), len(runs)),
        "first_meaningful_audio_p50_ms": _percentile(first_audio, 50),
        "first_meaningful_audio_p95_ms": _percentile(first_audio, 95),
        "barge_in_stop_p50_ms": _percentile(barge_in, 50),
        "backend_decision_p95_ms": _percentile(backend, 95),
        "sync_lag_p50_ms": _percentile(sync_lag, 50),
        "sync_lag_p95_ms": _percentile(sync_lag, 95),
        "cost_per_successful_workflow_inr": (
            round(sum(costs) / len(successful), 2) if costs and successful else None
        ),
    }
