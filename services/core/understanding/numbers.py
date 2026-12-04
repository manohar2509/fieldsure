"""Spoken quantity normaliser (spec 10.2).

Turns a phrase such as "teen kilo", "2 1/2 kg", "paune teen kilo" or "teen nahi, do kilo" into an
integer number of base units: grams for weight, pieces for counts. Whatever it cannot read with
certainty comes back as `Clarify`. It never guesses. Pure code, no database, no model.

It fixes parsing, not mishearing: a plausible wrong value still has to be caught by the
read-back and the confirmation.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Literal

from services.core.understanding.transcript import strip_non_speech

Unit = Literal["g", "pc"]


@dataclass(frozen=True)
class Quantity:
    qty: int  # grams or pieces
    unit: Unit
    number: Fraction  # what was said, in kilos for weight


@dataclass(frozen=True)
class Clarify:
    reason: str  # a short English reason for the log. The agent asks its own question.


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# ---- vocabulary -------------------------------------------------------------------------

_ONES = {
    0: "zero shunya sifar poojyam शून्य సున్నా",
    1: "ek one 1 एक ఒకటి",
    2: "do two rendu दो రెండు",
    3: "teen tin three moodu तीन మూడు",
    4: "char chaar four naalugu चार నాలుగు",
    5: "paanch panch five aidu पांच पाँच ఐదు",
    6: "chhe chah che six aaru छह छः ఆరు",
    7: "saat seven edu सात ఏడు",
    8: "aath ath eight enimidi आठ ఎనిమిది",
    9: "nau nine tommidi नौ తొమ్మిది",
    10: "das dus ten padi दस పది",
    11: "gyarah eleven ग्यारह",
    12: "barah twelve बारह",
    15: "pandrah pandra fifteen पंद्रह",
    20: "bees bis twenty iravai बीस ఇరవై",
    25: "pachees twentyfive पच्चीस",
    30: "tees thirty तीस",
    40: "chalis chaalis forty चालीस",
    50: "pachaas pachas fifty पचास",
}

_NUM: dict[str, int] = {w: n for n, words in _ONES.items() for w in words.split()}
_HUNDRED = _words("sau hundred nooru सौ నూరు")
_THOUSAND = _words("hazaar hazar thousand veyyi हज़ार हजार వెయ్యి")
_WORD_FRACTION = {  # valid only when they stand alone
    **dict.fromkeys(_words("paav paavu pav पाव పావు"), Fraction(1, 4)),
    **dict.fromkeys(_words("aadha adha ara आधा अधा అర"), Fraction(1, 2)),
    **dict.fromkeys(_words("mukkaalu mukkalu ముక్కాలు"), Fraction(3, 4)),
}
_SPECIAL = {  # one word for a whole quantity, valid only when they stand alone
    **dict.fromkeys(_words("dedh डेढ़ डेढ okatinnara ఒకటిన్నర"), Fraction(3, 2)),
    **dict.fromkeys(_words("dhai dhaai ढाई rendunnara రెండున్నర"), Fraction(5, 2)),
}
_PAUNE = _words("paune poune pone पौने")  # X minus a quarter
_SAWA = _words("sawa sava सवा")  # X plus a quarter
_SAADHE = _words("saadhe sadhe saade sade saarhe sarhe साढ़े साढे साड़े")  # X plus a half, from 3 upward
_POINT = _words("point poin dot decimal पॉइंट పాయింట్")  # spoken decimal point
# "or" between two quantities: the technician has not decided, so nothing may be picked.
_ALTERNATIVE = _words("ya or leda या లేదా")
# "kar do" is "please do it", not "kar 2"
_VERB_BEFORE_DO = _words("kar daal dal laga bhar rakh badal nikal कर डाल लगा")
_CORRECT = _words("nahi nahin nahee kaadu kaadhu no नहीं नही కాదు")

_KILO = _words(
    "kilo kilos kilola kilolu kg kgs kilogram kilograms kilogramme "
    "किलो किलोग्राम కిలో కిలోల కిలోలు కిలోగ్రాము"
)
_GRAM = _words("gram grams gm gms g ग्राम గ్రాము గ్రాములు")
_PIECE = _words("piece pieces pc pcs nag nang नग")
_OKATI = {"okati", "ఒకటి"}  # "one", and also the Telugu word for one piece (spec 10.2)


# Public names for the vocabulary, used by phrases.py.
NUMBER_WORDS = _NUM
KILO_WORDS = _KILO
GRAM_WORDS = _GRAM


class _K(Enum):
    NUM = 1
    HUNDRED = 2
    THOUSAND = 3
    WORD_FRAC = 4
    SPECIAL = 5
    PAUNE = 6
    SAWA = 7
    SAADHE = 8
    DIGIT_FRAC = 9
    UNIT = 10
    CORRECT = 11
    OTHER = 12
    POINT = 13


@dataclass(frozen=True)
class _Tok:
    kind: _K
    value: Fraction = Fraction(0)
    unit: Unit | None = None
    unit_scale: int = 1  # grams per spoken unit: 1000 for kilo, 1 for gram
    literal: bool = False  # written as digits, as in "100" (not a number word)


DIGIT_TABLES = (
    str.maketrans("०१२३४५६७८९", "0123456789"),  # Devanagari
    str.maketrans("౦౧౨౩౪౫౬౭౮౯", "0123456789"),  # Telugu
)


_UNIT_WORDS = sorted(_KILO | _GRAM | _PIECE, key=len, reverse=True)
# A unit glued to a digit, as in "3kg". Part names such as "R410A" are left whole.
ATTACHED_UNIT = re.compile(
    r"(?<=\d)(?=(?:" + "|".join(re.escape(w) for w in _UNIT_WORDS) + r")(?![^\W\d_]))"
)


def _tokens(phrase: str) -> list[str]:
    s = strip_non_speech(phrase).lower().translate(DIGIT_TABLES[0]).translate(DIGIT_TABLES[1])
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)  # 2,500 -> 2500
    s = ATTACHED_UNIT.sub(" ", s)  # 3kg -> 3 kg
    s = re.sub(r"[,;:!?।]", " , ", s)  # a comma is a correction boundary candidate
    s = re.sub(r"(?<!\d)\.(?!\d)", " ", s)  # a full stop, not a decimal point
    return _merge_spoken(_decimals([t for t in s.split() if t]))


def _digit_valued(word: str) -> bool:
    return bool(re.fullmatch(r"\d", word)) or (word in _NUM and 0 <= _NUM[word] <= 9)


def _decimals(toks: list[str]) -> list[str]:
    """"two point five" becomes "2.5". A decimal point that cannot be merged stays a POINT token,
    which makes the whole number unreadable (Clarify) instead of dropping the part before it."""
    out: list[str] = []
    i = 0
    while i < len(toks):
        word = toks[i]
        if word in _POINT and out and (_digit_valued(out[-1]) or out[-1].isdigit()) and (
                len(out) < 2 or _classify(out[-2]).kind not in _NUMBER_KINDS):
            j = i + 1
            while j < len(toks) and _digit_valued(toks[j]):
                j += 1
            if j > i + 1:
                whole = out.pop()
                whole = whole if whole.isdigit() else str(_NUM[whole])
                out.append(whole + "." + "".join(
                    t if t.isdigit() else str(_NUM[t]) for t in toks[i + 1:j]))
                i = j
                continue
        out.append(word)
        i += 1
    return out


def _merge_spoken(toks: list[str]) -> list[str]:
    """Drop the imperative "do" in "kar do 3 kilo". "kar do kilo" stays, where "do" is two."""
    out: list[str] = []
    for i, word in enumerate(toks):
        nxt = _classify(toks[i + 1]).kind if i + 1 < len(toks) else None
        if (word in {"do", "दो"} and out and out[-1] in _VERB_BEFORE_DO
                and nxt != _K.UNIT):
            continue
        out.append(word)
    return out


def _classify(word: str) -> _Tok:
    if re.fullmatch(r"\d+(\.\d+)?", word):
        return _Tok(_K.NUM, Fraction(word), literal=True)
    if re.fullmatch(r"\d+/\d+", word):
        top, bottom = word.split("/")
        if int(bottom) == 0:
            return _Tok(_K.OTHER)
        return _Tok(_K.DIGIT_FRAC, Fraction(int(top), int(bottom)))
    if word in _POINT:
        return _Tok(_K.POINT)
    if word in _OKATI:
        return _Tok(_K.NUM, Fraction(1), unit="pc")
    if word in _NUM:
        return _Tok(_K.NUM, Fraction(_NUM[word]))
    if word in _HUNDRED:
        return _Tok(_K.HUNDRED)
    if word in _THOUSAND:
        return _Tok(_K.THOUSAND)
    if word in _WORD_FRACTION:
        return _Tok(_K.WORD_FRAC, _WORD_FRACTION[word])
    if word in _SPECIAL:
        return _Tok(_K.SPECIAL, _SPECIAL[word])
    if word in _PAUNE:
        return _Tok(_K.PAUNE)
    if word in _SAWA:
        return _Tok(_K.SAWA)
    if word in _SAADHE:
        return _Tok(_K.SAADHE)
    if word in _CORRECT:
        return _Tok(_K.CORRECT)
    if word in _KILO:
        return _Tok(_K.UNIT, unit="g", unit_scale=1000)
    if word in _GRAM:
        return _Tok(_K.UNIT, unit="g", unit_scale=1)
    if word in _PIECE:
        return _Tok(_K.UNIT, unit="pc")
    return _Tok(_K.OTHER)


_NUMBER_KINDS = {
    _K.NUM, _K.HUNDRED, _K.THOUSAND, _K.WORD_FRAC, _K.SPECIAL, _K.PAUNE, _K.SAWA, _K.SAADHE,
    _K.DIGIT_FRAC, _K.POINT,
}


def _can_add(current: Fraction, v: Fraction) -> bool:
    """Whether `v` may follow `current` inside one group below a thousand, as in "twenty five"."""
    if current == 0:
        return True
    if current % 100 == 0 and v < 100:
        return True
    return 20 <= current < 100 and current % 10 == 0 and 0 < v < 10


def _whole(run: list[_Tok]) -> Fraction | None:
    """Evaluate NUM, HUNDRED, THOUSAND and DIGIT_FRAC tokens. None when it makes no sense."""
    total = Fraction(0)
    current = Fraction(0)
    fraction_seen = False
    for tok in run:
        if fraction_seen:
            return None  # nothing may follow a fraction
        if tok.kind == _K.NUM:
            if tok.value >= 100 and current != 0:
                return None
            if not _can_add(current, tok.value):
                return None
            current += tok.value
        elif tok.kind == _K.HUNDRED:
            current = max(current, Fraction(1)) * 100
        elif tok.kind == _K.THOUSAND:
            total += max(current, Fraction(1)) * 1000
            current = Fraction(0)
        elif tok.kind == _K.DIGIT_FRAC:
            if total + current != 0 and tok.value >= 1:
                return None
            current += tok.value
            fraction_seen = True
        else:
            return None
    return total + current


def _evaluate(run: list[_Tok]) -> Fraction | Clarify:
    kinds = [t.kind for t in run]
    if kinds[0] in (_K.PAUNE, _K.SAWA, _K.SAADHE):
        rest = run[1:]
        if not rest:
            if kinds[0] == _K.SAWA:
                return Fraction(5, 4)  # "sawa" alone: one and a quarter
            return Clarify("paune or saadhe needs a number after it")
        base = _whole(rest)
        if base is None or base != int(base):
            return Clarify("could not read the number after paune, sawa or saadhe")
        if kinds[0] == _K.PAUNE:
            return base - Fraction(1, 4)
        if kinds[0] == _K.SAWA:
            return base + Fraction(1, 4)
        if base < 3:
            return Clarify("saadhe is only used from 3 upward")
        return base + Fraction(1, 2)
    if _K.WORD_FRAC in kinds or _K.SPECIAL in kinds:
        if len(run) != 1:
            return Clarify("a fraction word must stand alone")
        return run[0].value
    if any(k in (_K.PAUNE, _K.SAWA, _K.SAADHE) for k in kinds):
        return Clarify("paune, sawa or saadhe must come first")
    if len(run) > 1 and all(t.literal for t in run):
        return Clarify("digit groups side by side, such as an id next to a quantity")
    value = _whole(run)
    if value is None:
        return Clarify("could not read the number")
    return value


def _segments(toks: list[str]) -> list[list[str]]:
    """Split at correction words. A comma only splits when a correction word is next to it."""
    segments: list[list[str]] = [[]]
    for t in toks:
        if _classify(t).kind == _K.CORRECT:
            segments.append([])
        elif t != ",":
            segments[-1].append(t)
    return segments


def _read_segment(words: list[str]) -> tuple[Fraction | None, _Tok | None, Clarify | None]:
    """The number and the unit in one segment. Returns (number, unit token, problem).

    A number counts as the quantity when a unit follows it directly, so ids such as "VRF 05"
    in the same phrase are ignored.
    """
    toks = [_classify(w) for w in words]
    runs: list[tuple[list[_Tok], _Tok | None]] = []
    loose: list[_Tok] = []
    i = 0
    while i < len(toks):
        if toks[i].kind in _NUMBER_KINDS:
            j = i
            while j < len(toks) and toks[j].kind in _NUMBER_KINDS:
                j += 1
            run, unit = toks[i:j], None
            if j < len(toks) and toks[j].kind == _K.UNIT:
                unit = toks[j]
                j += 1
            elif any(t.unit == "pc" for t in run):  # "okati" also means one piece
                unit = _Tok(_K.UNIT, unit="pc")
            runs.append((run, unit))
            i = j
        else:
            if toks[i].kind == _K.UNIT:
                loose.append(toks[i])
            i += 1

    with_unit = [r for r in runs if r[1] is not None]
    if len(with_unit) > 1:
        return None, None, Clarify("more than one quantity in the phrase")
    if with_unit:
        run, unit = with_unit[0]
        if unit is not None and any((u.unit, u.unit_scale) != (unit.unit, unit.unit_scale)
                                    for u in loose):
            return None, None, Clarify("two different units in the phrase")
    elif len(runs) == 1:
        run = runs[0][0]
        if len(loose) > 1:
            return None, None, Clarify("more than one unit in the phrase")
        unit = loose[0] if loose else None
    elif runs:
        return None, None, Clarify("more than one number and no unit")
    else:
        return None, (loose[0] if len(loose) == 1 else None), None
    number = _evaluate(run)
    if isinstance(number, Clarify):
        return None, unit, number
    return number, unit, None


def canonical_integer_tokens(words: list[str]) -> list[str]:
    """Collapse only grammatical integer runs; part identifiers remain whole tokens.

    Reuse the quantity parser's integer evaluator. Repeated scales such as `six
    hundred four hundred` are ambiguous and stay uncollapsed, never a guessed amount.
    Punctuation supplied as separate tokens is a boundary between numbers.
    """
    out: list[str] = []
    i = 0
    kinds = {_K.NUM, _K.HUNDRED, _K.THOUSAND}
    while i < len(words):
        if _classify(words[i]).kind not in kinds:
            out.append(words[i])
            i += 1
            continue
        end = i
        while end < len(words) and _classify(words[end]).kind in kinds:
            end += 1
        run = [_classify(word) for word in words[i:end]]
        thousand = [j for j, tok in enumerate(run) if tok.kind == _K.THOUSAND]
        groups = [run] if not thousand else [run[:thousand[0]], run[thousand[0] + 1:]]
        valid = (len(thousand) <= 1
                 and not (len(run) > 1 and all(word.isdigit() for word in words[i:end]))
                 and all(sum(tok.kind == _K.HUNDRED for tok in group) <= 1 for group in groups))
        value = _whole(run) if valid else None
        if len(run) == 1 and words[i][0].isdigit():
            out.append(words[i])  # preserve standalone SKU digits, including leading zeros
        elif value is not None and value.denominator == 1:
            out.append(str(int(value)))
        else:
            out.extend(words[i:end])
        i = end
    return out


def _trailing_rejection(toks: list[str]) -> Quantity | Clarify:
    """Accept `Y with unit, X kaadu/nahi` only with an explicit distinct rejected value.

    A comma marks the direction; without it a trailing negation remains ambiguous.
    The rejected side contains numbers/units only, never another part or instruction.
    """
    if toks.count(",") != 1 or sum(_classify(t).kind == _K.CORRECT for t in toks) != 1:
        return Clarify("a trailing rejection needs one clear quantity and a rejected alternative")
    split = toks.index(",")
    accepted, rejected = toks[:split], toks[split + 1:-1]
    if not rejected or any(_classify(t).kind not in _NUMBER_KINDS | {_K.UNIT}
                           for t in rejected):
        return Clarify("the rejected alternative is not a clear quantity")
    value = parse_quantity(" ".join(accepted))
    if isinstance(value, Clarify):
        return value
    _, accepted_unit, _ = _read_segment(accepted)
    number, rejected_unit, problem = _read_segment(rejected)
    if problem or number is None or number <= 0 or accepted_unit is None:
        return Clarify("the rejected alternative is not a clear quantity")
    if rejected_unit is not None and rejected_unit.unit != accepted_unit.unit:
        return Clarify("the rejected alternative uses a different unit")
    scale = rejected_unit.unit_scale if rejected_unit else accepted_unit.unit_scale
    if number * scale == value.qty:
        return Clarify("the same quantity was both requested and rejected")
    return value


def parse_quantity(phrase: str) -> Quantity | Clarify:
    """Read one quantity from a spoken phrase. `Clarify` when it is not certain.

    "X nahi, Y" replaces X with Y. The unit may come from either half.
    """
    toks = _tokens(phrase)
    if any(t in _ALTERNATIVE for t in toks):
        return Clarify("two quantities were offered with 'or'")
    if toks and _classify(toks[-1]).kind == _K.CORRECT:
        return _trailing_rejection(toks)
    segments = _segments(toks)
    if not any(segments):
        return Clarify("nothing to read")
    if len(segments) > 1 and not segments[-1]:
        return Clarify("a correction word with nothing after it")
    unit: _Tok | None = None
    number: Fraction | None = None
    for i, seg in enumerate(segments):  # only the last half has to be clear
        n, u, problem = _read_segment(seg)
        if u is not None:
            unit = u
        if i == len(segments) - 1:
            if problem is not None:
                return problem
            number = n
    if number is None:
        return Clarify("no number in the phrase")
    if number <= 0:
        return Clarify("the quantity must be more than zero")
    if unit is None or unit.unit is None:
        return Clarify("no unit, or a unit that is not known")
    if unit.unit == "pc":
        if number != int(number):
            return Clarify("pieces must be a whole number")
        return Quantity(qty=int(number), unit="pc", number=number)
    grams = number * unit.unit_scale
    if grams != int(grams):
        return Clarify("more precise than one gram")
    return Quantity(qty=int(grams), unit="g", number=number)
