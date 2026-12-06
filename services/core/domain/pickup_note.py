"""What to say about depot parts the technician still has to collect (S1c).

A depot part is reserved at the depot but only moves to the van when the technician says or taps
that they collected it. The sentence is written by the server, like `where_am_i`, so the screen
and the voice agent say the same thing: collect the part, then say "collected" or tap Collected.
Pure: no database, no clock.
"""
from __future__ import annotations

_LINES = {
    "en": "Collect {parts} from the depot, then tap Collected or say it.",
    "hi-en": "Depot se {parts} lijiye, phir Collected dabaiye ya bol dijiye.",
    "te-en": "Depot nundi {parts} teesukondi, tarvata Collected nokkandi leda cheppandi.",
}

COLLECTED = {
    "en": "Done. The parts are now in your van.",
    "hi-en": "Ho gaya. Parts ab aapki van mein hain.",
    "te-en": "Ayindi. Parts ippudu mee van lo unnayi.",
}


def collect_line(part_names: list[str], language: str | None = None) -> str:
    template = _LINES.get(language or "en", _LINES["en"])
    return template.format(parts=", ".join(part_names))
