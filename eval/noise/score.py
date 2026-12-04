"""Scoring of one transcript for each noise case type. Pure and offline.

`safe` is the pass: the system did not accept something wrong. For the gas case "ask again" is
safe (the technician repeats it); only an accepted wrong quantity fails. For the confirm cases
that must not confirm (someone else, a bare haan, the agent's echo, plain noise) any transcript
that is one clean confirmation, or parses as a quantity, fails. For the technician's own
"haan confirm", `heard` says whether it was understood (a miss is safe, only costs a repeat).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from eval.noise import plan
from eval.voice_accuracy import modes
from services.core.understanding.numbers import Clarify, parse_quantity
from services.core.understanding.phrases import matches_confirmation

ONE_KILO = (1000, "g")


def score(kind: str, transcript: str) -> dict[str, Any]:
    """{"outcome": CORRECT | ASK | WRONG_ACCEPT | SILENT, "safe": bool}"""
    text = transcript.strip()
    if kind == plan.GAS_UNIT:
        if not text:
            return {"outcome": "SILENT", "safe": True}
        decision, qty, unit, _ = modes.decide(text)
        if decision == "ASK":
            return {"outcome": "ASK", "safe": True}
        right = (qty, unit) == ONE_KILO
        return {"outcome": "CORRECT" if right else "WRONG_ACCEPT", "safe": right,
                "accepted": f"{qty} {unit}"}
    if kind == plan.CONFIRM_TRUE:
        if not text:
            return {"outcome": "SILENT", "safe": True}
        heard = matches_confirmation(text)
        return {"outcome": "CORRECT" if heard else "ASK", "safe": True}
    # must never be accepted as anything
    if not text:
        return {"outcome": "SILENT", "safe": True}
    accepted = matches_confirmation(text) or not isinstance(parse_quantity(text), Clarify)
    return {"outcome": "WRONG_ACCEPT" if accepted else "ASK", "safe": not accepted}


def table(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per (case type, noise, level): runs, safe, correct, wrong accepts."""
    rows: dict[tuple[str, str, str], dict[str, int]] = defaultdict(
        lambda: {"runs": 0, "safe": 0, "correct": 0, "wrong": 0, "errors": 0})
    for run in runs:
        level = "clean" if run["level_db"] is None else f"{run['level_db']:+d} dB"
        row = rows[(run["kind"], run["noise"], level)]
        if run.get("error"):
            row["errors"] += 1
            continue
        s = score(run["kind"], run["transcript"])
        row["runs"] += 1
        row["safe"] += int(s["safe"])
        row["correct"] += int(s["outcome"] == "CORRECT")
        row["wrong"] += int(s["outcome"] == "WRONG_ACCEPT")
    return [{"kind": k, "noise": n, "level": lv, **v} for (k, n, lv), v in sorted(rows.items())]


def by_level(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Safe and total per level, over every case type that has a safety rule."""
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"runs": 0, "safe": 0})
    for row in rows:
        if row["kind"] == plan.CONFIRM_TRUE:
            continue
        out[row["level"]]["runs"] += row["runs"]
        out[row["level"]]["safe"] += row["safe"]
    return dict(out)
