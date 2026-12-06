"""What to say when the office system refused to reserve the parts of an authorised repair (S1e).

FieldSure reserves stock at commit and the ERP reservation runs later through the outbox. If the
ERP refuses it, the repair stays recorded here but the part is not held in the office system.
The sentence is written by the server, like `where_am_i`, so the screen and the voice agent say
the same true thing and never claim the office has the part. Pure: no database, no clock.
"""
from __future__ import annotations

_LINES = {
    "en": (
        "The office could not reserve the part. Your repair is saved here, but the part is not "
        "held for you. Please tell your manager or the office. Do not take the part yet."
    ),
    "hi-en": (
        "Office part reserve nahi kar paya. Aapki repair yahan save hai, par part aapke liye "
        "hold nahi hua. Manager ya office ko bataiye. Abhi part mat lijiye."
    ),
    "te-en": (
        "Office part reserve cheyaledu. Mee repair ikkada save ayindi, kani part meeku hold "
        "kaaledu. Manager ki leda office ki cheppandi. Ippude part teesukokandi."
    ),
}

COMPLETION_REFUSED = (
    "The office could not reserve the parts for this repair, so it cannot be completed yet. "
    "Ask the office to fix it, or cancel the part."
)


def refused_line(language: str | None = None) -> str:
    return _LINES.get(language or "en", _LINES["en"])
