"""Split one needed quantity of a part across sources (S1d, CR39). Pure: no database, no clock.

The model says how many of a part the job needs. The server decides where they come from, in a
fixed order: the technician's van, then depots, then procurement (order it). Each portion becomes
its own draft line with its own source, so approvals, caps, stock checks, reservations, pick-up
and procurement all work per portion as they did per line. Integer base units only.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from services.core.domain.vocab import WarehouseKind


@dataclass(frozen=True)
class Portion:
    warehouse_id: str
    qty: int


def source_order(
    sources: Mapping[str, str], van_id: str | None = None
) -> list[tuple[str, str]]:
    """Warehouses in the order the server fills them: own van, depots, procurement.

    When the technician's van is known, other vans are never used. Without one every van is
    offered, as the stock options always did.
    """
    vans = sorted(w for w, kind in sources.items() if kind == WarehouseKind.VAN.value)
    if van_id is not None and van_id in vans:
        vans = [van_id]
    depots = sorted(w for w, kind in sources.items() if kind == WarehouseKind.DEPOT.value)
    procurement = sorted(
        w for w, kind in sources.items() if kind == WarehouseKind.PROCUREMENT.value
    )
    return [(w, sources[w]) for w in [*vans, *depots, *procurement]]


def plan(
    part_id: str,
    qty: int,
    sources: Mapping[str, str],
    stock: Mapping[tuple[str, str], int],
    van_id: str | None = None,
) -> list[Portion] | None:
    """Fill `qty` from the van, then depots, then procurement. None when nothing can supply it
    (no procurement source and the stock is short): the line then stays without a source and
    the stock rule asks for a choice, as before."""
    left = qty
    portions: list[Portion] = []
    for warehouse_id, kind in source_order(sources, van_id):
        if left <= 0:
            break
        if kind == WarehouseKind.PROCUREMENT.value:
            take = left
        else:
            take = min(left, max(0, stock.get((warehouse_id, part_id), 0)))
        if take > 0:
            portions.append(Portion(warehouse_id, take))
            left -= take
    return portions if left == 0 and portions else None


def cancel_order(kinds: Mapping[str, str], warehouse_ids: Sequence[str]) -> list[str]:
    """The order a cancelled quantity is taken from the portions: what is only on order first,
    then the depot, then the van. A part already in the van is dropped last."""
    rank = {WarehouseKind.PROCUREMENT.value: 0, WarehouseKind.DEPOT.value: 1,
            WarehouseKind.VAN.value: 2}
    return sorted(warehouse_ids, key=lambda w: (rank.get(kinds.get(w, ""), 3), w))


_FROM = {"en": "from", "hi-en": "se", "te-en": "nundi"}


def portion_phrase(
    qty_text: str, warehouse_name: str, to_order: str | None, language: str | None
) -> str:
    """One portion in plain words: "2 from Van 7", "1 to be ordered, about 2 to 3 days"."""
    if to_order is not None:
        return f"{qty_text} {to_order}"
    word = _FROM.get(language or "en", _FROM["en"])
    if language in ("hi-en", "te-en"):
        return f"{qty_text} {warehouse_name} {word}"
    return f"{qty_text} {word} {warehouse_name}"


def split_sentence(
    total_text: str, name: str, charge: str, portions: Sequence[str]
) -> str:
    """"6 Compressor, charged: 2 from Van 7, 3 from Madhapur depot, 1 to be ordered"."""
    return f"{total_text} {name}, {charge}: " + ", ".join(portions)
