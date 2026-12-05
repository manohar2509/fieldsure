"""Exact foreground voice-session controls, separate from business cancellation.

Only a whole explicit utterance is a command. Quotes, questions, negations and
extra words fail closed. The reducer additionally requires fresh current speech.
"""
from __future__ import annotations

import unicodedata
from typing import Literal

SessionCommand = Literal["pause", "end"]

_COMMANDS: dict[str, SessionCommand] = {
    "stop": "pause", "pause": "pause", "stop listening": "pause",
    "stop voice": "pause", "stop talking": "pause", "stop speaking": "pause",
    "pause listening": "pause", "pause voice": "pause",
    "please stop": "pause", "stop please": "pause",
    "ruko": "pause", "रुको": "pause", "बस": "pause",
    "aapu": "pause", "ఆపు": "pause",
    "vinadam aapandi": "pause", "వినడం ఆపండి": "pause",
    "sunna band karo": "pause", "awaaz pause karo": "pause",
    "सुनना बंद करो": "pause", "वॉइस पॉज़ करो": "pause",
    "vinadam aapu": "pause", "voice pause cheyyi": "pause",
    "voice pause cheyi": "pause",
    "వినడం ఆపు": "pause", "వాయిస్ పాజ్ చేయి": "pause",
    "end voice session": "end", "end session": "end",
    "voice session band karo": "end", "session band karo": "end",
    "वॉइस सेशन बंद करो": "end", "सेशन बंद करो": "end",
    "voice session aapey": "end", "session mugincu": "end",
    "వాయిస్ సెషన్ ముగించు": "end", "సెషన్ ముగించు": "end",
}


def session_command(text: str) -> SessionCommand | None:
    if any(char in text for char in '\'"“”‘’«»?？'):
        return None
    normalized = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    return _COMMANDS.get(normalized.rstrip(".!। "))
