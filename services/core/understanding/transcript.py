"""Non-speech markers in Live transcripts.

The input transcription sometimes carries markers such as `<no speech>{pause}`, `<noise>` or
`[music]`. They are not words. Pure code, no database, no model.
"""
from __future__ import annotations

import re

# A short marker in angle, curly or square brackets. Spoken words never contain these.
_MARKER = re.compile(r"<[^<>]{0,40}>|\{[^{}]{0,40}\}|\[[^\[\]]{0,40}\]|\([^()]{0,40}\)")


def strip_non_speech(text: str) -> str:
    """The transcript without bracketed markers, spaces collapsed."""
    return " ".join(_MARKER.sub(" ", text).split())


def is_non_speech(text: str) -> bool:
    """True when nothing but markers and punctuation is left, so there is nothing to act on."""
    return not any(ch.isalnum() for ch in strip_non_speech(text))
