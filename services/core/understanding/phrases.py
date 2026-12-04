"""Matching spoken text against what the server expects (spec 9.2).

Two jobs: does the model's read-back contain every critical field, and is a transcript one
complete confirmation phrase with no negation. Pure code. Both sides are put into a canonical
form first, because transcripts turn "teen" into "3" and "kilos" into "kg".
"""
from __future__ import annotations

import re
import unicodedata

from services.core.understanding.numbers import (
    ATTACHED_UNIT,
    DIGIT_TABLES,
    GRAM_WORDS,
    KILO_WORDS,
    NUMBER_WORDS,
    canonical_integer_tokens,
)
from services.core.understanding.transcript import strip_non_speech

CONFIRM_PHRASES = (
    "haan confirm", "han confirm", "haa confirm", "avunu confirm", "avnu confirm", "yes confirm",
    "हाँ कन्फर्म", "हां कन्फर्म", "हाँ कन्फ़र्म", "हां कन्फ़र्म", "అవును కన్ఫర్మ్", "యెస్ కన్ఫర్మ్",
    # Live writes the Hindi phrase with an anusvara ("कंफर्म") in most runs (voice accuracy study).
    "हाँ कंफर्म", "हां कंफर्म", "हाँ कंफ़र्म", "हां कंफ़र्म",
)
NEGATIONS = frozenset({
    "nahi", "nahin", "nahee", "no", "not", "kaadu", "kaadhu", "never", "cancel", "stop", "wait",
    "ruko", "mat", "dont", "don't", "नहीं", "नही", "मत", "रुको", "కాదు", "వద్దు", "ఆగండి",
})


def canonical_text(text: str) -> str:
    """Lower case, no punctuation, digits as ascii, number words as digits, units as kg and g."""
    s = text.lower().translate(DIGIT_TABLES[0]).translate(DIGIT_TABLES[1])
    s = re.sub(r"\b\d{1,3}(?:,\d{2})*,\d{3}\b",
               lambda match: match.group().replace(",", ""), s)
    s = ATTACHED_UNIT.sub(" ", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)
    # Punctuation and symbols become spaces. Combining marks in Hindi and Telugu stay.
    s = "".join(
        " | " if unicodedata.category(c)[0] in "PS" and c not in "./'-" else c for c in s
    )
    out = []
    for tok in canonical_integer_tokens(s.split()):
        if tok in NUMBER_WORDS:
            out.append(str(NUMBER_WORDS[tok]))
        elif tok in KILO_WORDS:
            out.append("kg")
        elif tok in GRAM_WORDS:
            out.append("g")
        else:
            out.append(tok.strip("-'"))
    # Currency words vary in mixed language transcripts; the amount remains critical.
    return " ".join(t for t in out if t not in {"rupee", "rupees", "rupaye", "rupay",
                                               "rupey", "rs", "रुपये", "రూపాయలు", "|", ""})


def _has_tokens(haystack: list[str], needle: list[str]) -> bool:
    n = len(needle)
    return n > 0 and any(haystack[i:i + n] == needle for i in range(len(haystack) - n + 1))


def readback_matches(spoken: str, critical: tuple[str, ...] | list[str]) -> bool:
    """True when every critical field is in the spoken text. A field may list alternatives
    with "|", for example "3 kg|3000 g". Wording around the fields does not matter."""
    heard = canonical_text(spoken).split()
    if not critical:
        return False  # nothing to check means nothing was prepared, so do not arm
    return all(
        any(_has_tokens(heard, canonical_text(alt).split()) for alt in field.split("|"))
        for field in critical
    )


def matches_confirmation(text: str) -> bool:
    """One complete utterance that is exactly an approved phrase, with no negation.

    "haan confirm" passes. "haan" alone, "haan confirm nahi", "haan confirm kar do" and
    "do kilo haan confirm" do not.
    """
    tokens = canonical_text(strip_non_speech(text)).split()
    if any(t in NEGATIONS for t in tokens):
        return False
    return " ".join(tokens) in {canonical_text(p) for p in CONFIRM_PHRASES}
