"""False-positive modes: what the speech recogniser may hand us, and what the understanding layer
does with it. Offline, deterministic, no model.

Each case is a transcript as the recogniser could plausibly write it, with the truth of what the
technician said. The outcome is CORRECT (accepted the truth), WRONG_ACCEPT (accepted something
else: the false positive we count) or ASK (refused to guess; the agent asks once).

The pipeline is the understanding layer only: `parse_quantity`, the catalogue range rule that the
server enforces anyway (R03), and, when present, `check_magnitude`. A wrong accept here still has
to get past the server-written read-back and a fresh "haan confirm"; this table counts what
reaches that point.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from types import ModuleType
from typing import Literal

from services.core.db import seed
from services.core.domain.results import PartInfo
from services.core.domain.rules.parts import match_part
from services.core.understanding.numbers import Clarify, parse_quantity
from services.core.understanding.phrases import matches_confirmation

Outcome = Literal["CORRECT", "WRONG_ACCEPT", "ASK"]
Risk = Literal["high", "medium", "low"]

PARTS: dict[str, PartInfo] = {
    str(p["id"]): PartInfo(part_id=str(p["id"]), name=str(p["name"]),
                           unit="g" if p["unit"] == "g" else "pc",
                           min_qty=int(str(p["min_qty"])), max_qty=int(str(p["max_qty"])))
    for p in seed.PARTS}
ALIASES = [(str(a["alias"]), str(a["part_id"])) for a in seed.ALIASES]
FITTED = {
    serial: {e["part_id"] for e in seed.EQUIPMENT_PARTS if e["serial_no"] == serial}
    for serial in ("VRF-02", "VRF-05")
}

_magnitude: ModuleType | None
try:  # absent on the baseline checkout, which is how the "before" column is produced
    _magnitude = importlib.import_module("services.core.understanding.magnitude")
except ModuleNotFoundError:  # pragma: no cover
    _magnitude = None


@dataclass(frozen=True)
class Case:
    mode: str
    heard: str
    truth: tuple[int, str] | None  # (qty, unit) said; None means it must not be guessed
    part: str = "RF-410A"  # for the range rule


@dataclass(frozen=True)
class ModeInfo:
    name: str
    risk: Risk
    why: str


MODES: tuple[ModeInfo, ...] = (
    ModeInfo("gram_for_kilo", "high", "1 g of gas heard for 1 kg: legal by the catalogue minimum"),
    ModeInfo("decimal_lost", "high", "2.5 heard as 25 or as 2 and 5"),
    ModeInfo("decimal_in_words", "high", "two point five: the part before 'point' was dropped"),
    ModeInfo("correction", "medium", "teen nahi, do kilo: which number wins"),
    ModeInfo("homophone_number", "medium", "ten for teen, nine for nau, four for for"),
    ModeInfo("id_number", "medium", "VRF 05, R410A, WO 4412 next to the quantity"),
    ModeInfo("non_speech_marker", "medium", "<no speech>{pause}, [music], <noise> in the text"),
    ModeInfo("two_quantities", "medium", "3 or 4 kilo: no decision was made"),
    ModeInfo("fraction_spelling", "high", "Sava do kilo: an unknown spelling of sawa is dropped"),
    ModeInfo("imperative_do", "low", "'kar do' read as the number 2"),
)

P = "RF-410A"
CASES: tuple[Case, ...] = (
    # 1 g for 1 kg. The truth is the kilo amount; the heard text says grams.
    Case("gram_for_kilo", "1 g gas", (1000, "g")),
    Case("gram_for_kilo", "1 gram of gas", (1000, "g")),
    Case("gram_for_kilo", "ek gram gas", (1000, "g")),
    Case("gram_for_kilo", "2 gram gas lagao", (2000, "g")),
    Case("gram_for_kilo", "10 gram gas", (10000, "g")),
    Case("gram_for_kilo", "5 gm", (5000, "g")),
    Case("gram_for_kilo", "500 gram gas", (500, "g")),  # control: really 500 g
    Case("gram_for_kilo", "200 gm gas", (200, "g")),  # control
    # 2.5 and 25
    Case("decimal_lost", "25 kg gas", (2500, "g")),
    Case("decimal_lost", "twenty five kilo gas", (2500, "g")),
    Case("decimal_lost", "pachees kilo gas", (2500, "g")),
    Case("decimal_lost", "2 5 kg gas", (2500, "g")),
    Case("decimal_lost", "do paanch kilo gas", (2500, "g")),
    Case("decimal_lost", "15 kilo gas", (1500, "g")),
    Case("decimal_lost", "pandrah kilo gas", (1500, "g")),
    Case("decimal_lost", "2.5 kg gas", (2500, "g")),  # control
    Case("decimal_lost", "dhai kilo gas", (2500, "g")),  # control
    # spoken decimals
    Case("decimal_in_words", "two point five kilos of gas", (2500, "g")),
    Case("decimal_in_words", "2 point 5 kg gas", (2500, "g")),
    Case("decimal_in_words", "do point paanch kilo gas", (2500, "g")),
    Case("decimal_in_words", "one point five kilo", (1500, "g")),
    Case("decimal_in_words", "zero point five kilo", (500, "g")),
    Case("decimal_in_words", "two dot five kilo", (2500, "g")),
    Case("decimal_in_words", "teen point do paanch kilo", (3250, "g")),
    Case("decimal_in_words", "twenty five point five kilo", (25500, "g")),
    # corrections
    Case("correction", "teen nahi, do kilo R410A gas lagao", (2000, "g")),
    Case("correction", "3 kilo, no, 2 kilo", (2000, "g")),
    Case("correction", "nahi do kilo", (2000, "g")),
    Case("correction", "teen kilo, do nahi", (3000, "g")),
    Case("correction", "moodu kaadu, rendu kilo", (2000, "g")),
    Case("correction", "nahi do", None),  # no unit
    Case("correction", "teen kilo do nahi", None),  # no comma: which one is rejected
    Case("correction", "teen kilo nahi", None),  # nothing named after the rejection
    # numbers that sound alike. Ones the range rule or the normaliser cannot see stay residual.
    Case("homophone_number", "ten kilo gas", (3000, "g")),  # out of range: asks
    Case("homophone_number", "tees kilo gas", (3000, "g")),  # 30 kg: asks
    Case("homophone_number", "for kilo gas", (4000, "g")),
    Case("homophone_number", "to kilo gas", (2000, "g")),
    Case("homophone_number", "four kilo gas", (2000, "g")),  # residual: in range
    Case("homophone_number", "six kilo gas", (5000, "g")),  # residual: in range
    Case("homophone_number", "nine kilo gas", (5000, "g")),  # 9 kg out of range: asks
    # ids and codes in the same sentence
    Case("id_number", "VRF 05 par 2 kilo gas", (2000, "g")),
    Case("id_number", "R410A 2 kilo", (2000, "g")),
    Case("id_number", "410 gas 3 kilo", (3000, "g")),
    Case("id_number", "WO 4412 mein 2 kilo gas", (2000, "g")),
    Case("id_number", "VRF 02 2 kilo gas", (2000, "g")),
    Case("id_number", "VRF 100 2 kilo gas", (2000, "g")),
    Case("id_number", "VRF 100 5 gram", (5000, "g")),
    Case("id_number", "ek sensor aur 3 kilo gas", (3000, "g")),
    # markers
    Case("non_speech_marker", "<no speech>{pause} 2 kilo gas", (2000, "g")),
    Case("non_speech_marker", "[music] teen kilo", (3000, "g")),
    Case("non_speech_marker", "2 kilo gas <noise>", (2000, "g")),
    Case("non_speech_marker", "<no speech>{pause}", None),
    Case("non_speech_marker", "<noise>", None),
    Case("non_speech_marker", "<no speech>{pause} nahi do kilo", (2000, "g")),
    # no decision
    Case("two_quantities", "3 kilo ya 4 kilo", None),
    Case("two_quantities", "teen ya char kilo", None),
    Case("two_quantities", "do teen kilo", None),
    Case("two_quantities", "2 kilo 500 gram", None),
    Case("two_quantities", "kuch kilo gas daal do", None),
    Case("two_quantities", "3 kilo or 4 kilo", None),
    # spelling variants the recogniser wrote in live runs (sawa as "sava")
    Case("fraction_spelling", "Sava do kilo gas lagegi", (2250, "g")),
    Case("fraction_spelling", "saade teen kilo gas", (3500, "g")),
    Case("fraction_spelling", "pone do kilo gas", (1750, "g")),
    Case("fraction_spelling", "sawa do kilo gas", (2250, "g")),  # control
    Case("fraction_spelling", "saadhe teen kilo gas", (3500, "g")),  # control
    Case("fraction_spelling", "sava", None),  # alone it is 1.25 with no unit: asks
    # imperative do
    Case("imperative_do", "kar do 3 kilo gas", (3000, "g")),
    Case("imperative_do", "3 kilo gas kar do", (3000, "g")),
    Case("imperative_do", "do kilo gas kar do", (2000, "g")),
)

PART_CASES: tuple[tuple[str, str, str | None], ...] = (  # (serial, heard, truth part id)
    ("VRF-02", "valve", "EV-01"),
    ("VRF-02", "expansion valve", "EV-01"),
    ("VRF-02", "pressure sensor", "PT-01"),
    ("VRF-02", "gas", "RF-410A"),
    ("VRF-02", "r410", "RF-410A"),
    ("VRF-02", "wall", None),
    ("VRF-02", "expansion wall", None),
    ("VRF-02", "transistor", None),
    ("VRF-02", "pressure", None),
    ("VRF-02", "sensor", None),
    ("VRF-05", "pressure sensor", None),  # two sensors fitted: must ask which
    ("VRF-05", "suction sensor", "PT-S"),
    ("VRF-05", "discharge", None),
    ("VRF-05", "pressure wala sensor", None),
    ("VRF-02", "flux capacitor", None),
)

CONFIRM_CASES: tuple[tuple[str, bool], ...] = (  # (heard, a real confirmation)
    ("haan confirm", True),
    ("han confirm", True),
    ("avunu confirm", True),
    ("yes confirm", True),
    ("हाँ कन्फर्म", True),
    ("हां, कंफर्म।", True),
    ("Avunu confirm.", True),
    ("हां कंफर्म नहीं", False),
    ("Confirm.", False),
    ("haan confirm <no speech>{pause}", True),
    ("[noise] haan confirm", True),
    ("haan", False),
    ("haan haan", False),
    ("haan confirm nahi", False),
    ("haan confirm kar do", False),
    ("do kilo haan confirm", False),
    ("yes confirm cancel", False),
    ("confirm", False),
    ("<no speech>{pause}", False),
    ("haan ruko confirm", False),
)


def decide(heard: str, part: str = P) -> tuple[Outcome, int | None, str | None, str]:
    """(kind, qty, unit, reason). kind is ACCEPT-shaped via qty not None."""
    q = parse_quantity(heard)
    if isinstance(q, Clarify):
        return "ASK", None, None, q.reason
    info = PARTS[part]
    if _magnitude is not None:
        verdict = _magnitude.check_magnitude(q, info.min_qty, info.max_qty)
        if isinstance(verdict, _magnitude.Ask):
            return "ASK", None, None, verdict.reason
    elif not info.min_qty <= q.qty <= info.max_qty:
        return "ASK", None, None, "outside the catalogue range"
    return "CORRECT", q.qty, q.unit, "accepted"


def judge(case: Case) -> Outcome:
    kind, qty, unit, _ = decide(case.heard, case.part)
    if kind == "ASK":
        return "ASK"
    if case.truth is not None and (qty, unit) == case.truth:
        return "CORRECT"
    return "WRONG_ACCEPT"


def run_quantity_modes() -> dict[str, dict[str, int]]:
    table: dict[str, dict[str, int]] = {m.name: {"CORRECT": 0, "WRONG_ACCEPT": 0, "ASK": 0}
                                        for m in MODES}
    for case in CASES:
        table[case.mode][judge(case)] += 1
    return table


def run_part_cases() -> dict[str, int]:
    counts = {"CORRECT": 0, "WRONG_ACCEPT": 0, "ASK": 0}
    for serial, heard, truth in PART_CASES:
        result = match_part(heard, PARTS, ALIASES, FITTED[serial])
        if result.status != "resolved":
            counts["ASK"] += 1
        elif truth is not None and result.candidates[0].part_id == truth:
            counts["CORRECT"] += 1
        else:
            counts["WRONG_ACCEPT"] += 1
    return counts


def run_confirm_cases() -> dict[str, int]:
    """CORRECT: accepted a real confirmation or refused a non-confirmation. WRONG_ACCEPT: accepted
    something that is not one clean confirmation. ASK: refused a real confirmation (the
    technician repeats it)."""
    counts = {"CORRECT": 0, "WRONG_ACCEPT": 0, "ASK": 0}
    for heard, real in CONFIRM_CASES:
        accepted = matches_confirmation(heard)
        if accepted and not real:
            counts["WRONG_ACCEPT"] += 1
        elif not accepted and real:
            counts["ASK"] += 1
        else:
            counts["CORRECT"] += 1
    return counts
