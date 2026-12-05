"""One short sentence per repeat-repair or authority flag, written by the server.

The model speaks `say_aloud` word for word. It never works out a number or a reason itself:
the days and the part come from the rule findings (R06), and R08 needs no figure at all.
The sentences hold no ids, no rule codes and no amounts, and each is under 12 words.
Pure functions: no database, no clock. The language values are those of the read-back.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

# The message `domain/rules/evaluate.py` writes for R06. A test builds a real finding and parses it,
# so a change of that wording fails here instead of silently dropping the sentence.
_R06_MESSAGE = re.compile(r"^(?P<part>\S+) was replaced on \S+, (?P<days>\d+) days ago$")

MAX_REPEAT_SENTENCES = 2


def client_cap_block(language: str | None) -> str:
    """A manager cannot override the client's preapproved spending limit (R09)."""
    return {
        "hi-en": "Client ki limit se upar hai. Request nahi gayi. Quantity badalni hai?",
        "te-en": "Client limit daatindi. Request pampaledu. Quantity marchala?",
    }.get(language or "en",
          "The client limit blocks this order. No request was sent. Change the quantity?")


def _ago(language: str, days: int) -> str:
    if language == "hi-en":
        return "aaj" if days == 0 else f"{days} din pehle"
    if language == "te-en":
        return "ee roju" if days == 0 else f"{days} rojula kritham"
    return "today" if days == 0 else f"{days} day{'' if days == 1 else 's'} ago"


def _repeat_sentence(language: str, part: str, days: int) -> str:
    when = _ago(language, days)
    if language == "hi-en":
        return f"{part} {when} badla tha. Manager dekhega."
    if language == "te-en":
        return f"{part} {when} marchaaru. Manager chustaru."
    return f"{part} was replaced {when}. Manager will check."


def _authority_sentence(language: str) -> str:
    if language == "hi-en":
        return "Yeh aapki limit se upar hai. Manager approve karega."
    if language == "te-en":
        return "Idi mee limit kanna ekkuva. Manager approve chestaru."
    return "This is above your limit. Manager must approve."


def say_aloud(findings: Iterable[Mapping[str, Any]], part_names: Mapping[str, str],
              language: str | None) -> str | None:
    """The sentence for the draft's repeat-repair (R06) and authority (R08) flags, or None.

    A finding whose facts cannot be read is left out: nothing is guessed. An unknown language
    falls back to English, as the read-back does.
    """
    lang = language if language in ("hi-en", "te-en") else "en"
    findings = list(findings)
    if any(f.get("severity") == "block" for f in findings):
        if any(f.get("code") == "CLIENT_CAP_EXCEEDED" for f in findings):
            return client_cap_block(lang)
        # A warning must never announce manager approval while a harder rule blocks progress.
        return None
    days_by_part: dict[str, int] = {}
    authority = False
    for finding in findings:
        rule = finding.get("rule")
        if rule == "R08":
            authority = True
        elif rule == "R06":
            found = _R06_MESSAGE.match(str(finding.get("message", "")))
            if found:
                part, days = found["part"], int(found["days"])
                days_by_part[part] = min(days, days_by_part.get(part, days))
    sentences = [_repeat_sentence(lang, part_names.get(part, part), days)
                 for part, days in sorted(days_by_part.items(), key=lambda kv: (kv[1], kv[0]))
                 [:MAX_REPEAT_SENTENCES]]
    if authority:
        sentences.append(_authority_sentence(lang))
    return " ".join(sentences) or None
