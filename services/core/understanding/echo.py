"""Say a quantity so that a wrong digit or unit is easy to hear.

Used for the confirmation read-back proposal: "2 point 5 kilo, that is 2500 gram". Digits are
spaced for the voice, so "25" is "2 5" and cannot be heard as "2.5" unnoticed. Pure code.
"""
from __future__ import annotations

from services.core.understanding.numbers import Quantity


def _spaced(digits: str) -> str:
    return " ".join("point" if ch == "." else ch for ch in digits)


def quantity_echo(q: Quantity) -> str:
    """Pieces: "3 pieces". Weight: the kilo form and the gram total, digits spaced."""
    if q.unit == "pc":
        return f"{_spaced(str(q.qty))} pieces"
    if q.qty % 1000 == 0:
        return f"{_spaced(str(q.qty // 1000))} kilo, {_spaced(str(q.qty))} gram"
    if q.qty >= 1000:
        kilos = f"{q.qty / 1000:.3f}".rstrip("0")
        return f"{_spaced(kilos)} kilo, {_spaced(str(q.qty))} gram"
    return f"{_spaced(str(q.qty))} gram"
