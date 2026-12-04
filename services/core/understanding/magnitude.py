"""Is a heard quantity believable for this part? (voice accuracy, change request 23 draft)

The normaliser reads what was said. The server's range rule (R03, `min_qty` to `max_qty`) refuses
what the catalogue forbids. This module covers the gap between them: a value that is legal but
looks like a mishearing, such as "1 g" of refrigerant gas (the catalogue minimum is 1 g, the
usual use is kilos), and a value out of range that has a near twin in range ("25 kg" when
"2.5 kg" fits). In both cases the agent should ask once, naming the alternatives, and never pick.

Pure code. It does not compute money and it approves nothing.
"""
from __future__ import annotations

from dataclasses import dataclass

from services.core.understanding.numbers import Quantity

# Below this a weighed quantity is more likely a mis-heard kilo than a real gram amount. Only
# applied to parts whose catalogue maximum is a kilo or more, so small-dose parts stay free.
LOW_GRAM_FLOOR = 50
_WEIGHED_MIN_MAX = 1000


@dataclass(frozen=True)
class Plausible:
    """Nothing odd. The read-back and the confirmation still follow."""


@dataclass(frozen=True)
class Ask:
    reason: str  # short English reason for the log; the agent asks its own question
    alternatives: tuple[int, ...] = ()  # in range, never chosen automatically


def _in_range(qty: int, min_qty: int, max_qty: int, unit: str) -> bool:
    floor = LOW_GRAM_FLOOR if unit == "g" and max_qty >= _WEIGHED_MIN_MAX else min_qty
    return max(min_qty, floor) <= qty <= max_qty


def confusion_alternatives(qty: int, unit: str, min_qty: int, max_qty: int) -> tuple[int, ...]:
    """Values a listener could have confused with `qty` that the catalogue allows.

    Weight only: grams for kilos (x1000, /1000) and a lost or added decimal point (x10, /10).
    Sorted, without duplicates, never including `qty` itself.
    """
    if unit != "g":
        return ()
    found = {qty * 1000, qty * 10}
    if qty % 10 == 0:
        found.add(qty // 10)
    if qty % 1000 == 0:
        found.add(qty // 1000)
    return tuple(sorted(v for v in found if v != qty and _in_range(v, min_qty, max_qty, unit)))


def check_magnitude(q: Quantity, min_qty: int, max_qty: int) -> Plausible | Ask:
    """Ask when the quantity is outside the catalogue range or implausibly small."""
    if q.qty > max_qty or q.qty < min_qty:
        return Ask("quantity outside the catalogue range",
                   confusion_alternatives(q.qty, q.unit, min_qty, max_qty))
    if q.unit == "g" and max_qty >= _WEIGHED_MIN_MAX and q.qty < LOW_GRAM_FLOOR:
        return Ask("very small weight for this part, maybe kilos",
                   confusion_alternatives(q.qty, q.unit, min_qty, max_qty))
    return Plausible()
