"""Number-word normaliser (spec 10.2). Every row has a positive and at least one negative test."""
from __future__ import annotations

import pytest

from services.core.understanding.numbers import Clarify, Quantity, parse_quantity


def grams(phrase: str) -> int:
    q = parse_quantity(phrase)
    assert isinstance(q, Quantity), f"{phrase!r} -> {q}"
    assert q.unit == "g"
    return q.qty


def pieces(phrase: str) -> int:
    q = parse_quantity(phrase)
    assert isinstance(q, Quantity), f"{phrase!r} -> {q}"
    assert q.unit == "pc"
    return q.qty


def clarifies(phrase: str) -> None:
    q = parse_quantity(phrase)
    assert isinstance(q, Clarify), f"{phrase!r} should need a question, got {q}"


# ---- whole numbers: words, digits, English inside Hindi and Telugu ------------------------

@pytest.mark.parametrize("phrase,expected", [
    ("teen kilo", 3000), ("tin kilo", 3000), ("3 kilo", 3000), ("three kg", 3000),
    ("do kilo", 2000), ("two kilo", 2000), ("moodu kilo", 3000), ("तीन किलो", 3000),
    ("3 किलो", 3000), ("మూడు కిలో", 3000), ("3 కిలో", 3000),
    ("३ kilo", 3000), ("bees kilo", 20000), ("pachaas gram", 50),
])
def test_whole_numbers(phrase, expected):
    assert grams(phrase) == expected


@pytest.mark.parametrize("phrase,expected", [
    ("char hazaar two hundred gram", 4200), ("four thousand two hundred gram", 4200),
    ("do sau gram", 200), ("two hundred pachaas gram", 250),
    ("twenty five gram", 25), ("2,500 gram", 2500), ("4200 gram", 4200),
    ("char hazaar 200 gram", 4200),
])
def test_compound_numbers(phrase, expected):
    assert grams(phrase) == expected


@pytest.mark.parametrize("phrase", [
    "teen char kilo",          # two small numbers in a row is not one number
    "twenty twenty kilo", "do do kilo", "zero kilo", "0 kilo", "",
])
def test_whole_numbers_negative(phrase):
    clarifies(phrase)


# ---- digits, decimals and fractions -------------------------------------------------------

@pytest.mark.parametrize("phrase,expected", [
    ("2 1/2 kilo", 2500), ("2 1/2 kg", 2500), ("2.5 kilo", 2500), ("1/2 kilo", 500),
    ("3/4 kilo", 750), ("0.25 kg", 250), ("2 1/2 కిలో", 2500),
])
def test_digit_fractions(phrase, expected):
    assert grams(phrase) == expected


@pytest.mark.parametrize("phrase", [
    "1/0 kilo",            # zero denominator
    "2 3/2 kilo",          # a mixed number needs a proper fraction
    "1/2 3 kilo",          # nothing may follow a fraction
    "0.0005 kilo",         # finer than one gram
])
def test_digit_fractions_negative(phrase):
    clarifies(phrase)


# ---- quarter, half and three-quarter words ------------------------------------------------

@pytest.mark.parametrize("phrase,expected", [
    ("paav kilo", 250), ("paavu kilo", 250), ("पाव किलो", 250),
    ("aadha kilo", 500), ("ara kilo", 500), ("అర కిలో", 500),
    ("mukkaalu kilo", 750),
])
def test_fraction_words(phrase, expected):
    assert grams(phrase) == expected


@pytest.mark.parametrize("phrase", [
    "do paav kilo",          # could mean 2.25 or 0.5, so ask
    "aadha teen kilo", "paav", "aadha piece",
])
def test_fraction_words_negative(phrase):
    clarifies(phrase)


# ---- paune, sawa, saadhe ------------------------------------------------------------------

@pytest.mark.parametrize("phrase,expected", [
    ("paune teen kilo", 2750), ("paune do kilo", 1750), ("paune 3 kilo", 2750),
    ("sawa teen kilo", 3250), ("sawa ek kilo", 1250), ("sawa kilo", 1250),
    ("saadhe teen kilo", 3500), ("saadhe char kilo", 4500), ("साढ़े तीन किलो", 3500),
])
def test_paune_sawa_saadhe(phrase, expected):
    assert grams(phrase) == expected


@pytest.mark.parametrize("phrase", [
    "paune kilo",            # paune needs a number
    "saadhe kilo",
    "saadhe do kilo",        # from 3 upward only; two and a half is "dhai"
    "saadhe ek kilo",
    "teen paune kilo",       # the modifier must come first
    "paune 2 1/2 kilo",      # only a whole number may follow
])
def test_paune_sawa_saadhe_negative(phrase):
    clarifies(phrase)


# ---- dedh, dhai, okatinnara, rendunnara ---------------------------------------------------

@pytest.mark.parametrize("phrase,expected", [
    ("dedh kilo", 1500), ("डेढ़ किलो", 1500), ("okatinnara kilo", 1500),
    ("dhai kilo", 2500), ("ढाई किलो", 2500), ("rendunnara kilo", 2500),
    ("రెండున్నర కిలో", 2500),
])
def test_dedh_dhai(phrase, expected):
    assert grams(phrase) == expected


@pytest.mark.parametrize("phrase", [
    "dedh dhai kilo", "do dhai kilo", "dhai", "dedh sau gram kilo",
])
def test_dedh_dhai_negative(phrase):
    clarifies(phrase)


# ---- corrections: "X nahi, Y" -------------------------------------------------------------

@pytest.mark.parametrize("phrase,expected", [
    ("teen nahi, do kilo", 2000),
    ("3 kilo nahi, 2 kilo", 2000),
    ("do kilo nahi teen", 3000),          # the unit comes from the first half
    ("teen kaadu, rendu kilo", 2000),
    ("teen kilo nahi, paune teen kilo", 2750),
    ("teen nahi, nahi, char kilo", 4000),
    ("nahi, do kilo", 2000),
])
def test_corrections(phrase, expected):
    assert grams(phrase) == expected


@pytest.mark.parametrize("phrase", [
    "teen kilo nahi",              # a correction with nothing after it
    "teen nahi, do",               # no unit anywhere
    "teen nahi, kilo",             # no number after the correction
])
def test_corrections_negative(phrase):
    clarifies(phrase)


# ---- units --------------------------------------------------------------------------------

@pytest.mark.parametrize("unit", ["kilo", "kg", "kgs", "किलो", "కిలో", "kilos", "KG", "Kilo."])
def test_weight_units_mean_grams(unit):
    assert grams(f"3 {unit}") == 3000


def test_attached_unit():
    assert grams("3kg") == 3000
    assert grams("2.5kg") == 2500


@pytest.mark.parametrize("unit", ["gram", "grams", "gm", "ग्राम"])
def test_gram_units(unit):
    assert grams(f"500 {unit}") == 500


@pytest.mark.parametrize("phrase,expected", [
    ("2 piece", 2), ("do piece", 2), ("3 nag", 3), ("teen nag", 3), ("2 pcs", 2),
    ("okati", 1), ("okati piece", 1), ("rendu piece", 2),
])
def test_piece_units(phrase, expected):
    assert pieces(phrase) == expected


def test_okati_with_a_weight_unit_is_one_kilo():
    assert grams("okati kilo") == 1000


@pytest.mark.parametrize("phrase", [
    "3 box", "teen dabba", "3 litre", "3",   # unknown or missing unit
    "3 kilo 2 piece",                       # two quantities
    "3 kilo piece",                         # no number for the piece, but two units
    "2.5 piece",                            # half a piece is not a quantity
    "paav piece",
])
def test_units_negative(phrase):
    clarifies(phrase)


# ---- the quantity inside a longer sentence ------------------------------------------------

def test_quantity_inside_a_sentence():
    assert grams("VRF 05 par teen kilo R410A gas chahiye") == 3000
    assert grams("mujhe 2 1/2 kilo gas chahiye") == 2500


def test_two_quantities_in_one_sentence_need_a_question():
    clarifies("teen kilo gas aur do kilo oil")


def test_no_number_needs_a_question():
    clarifies("gas chahiye")


# ---- real transcripts from the Gemini Live spike (3 Dec 2026) ----------------------------

@pytest.mark.parametrize("transcript,expected", [
    ("मुझे VRF 05 पर 3 किलो R410A गैस और एक प्रेशर सेंसर बदलना है।", 3000),
    ("ఈ యూనిట్ కి రెండున్నర కిలోల గ్యాస్ కావాలి.", 2500),
    ("I need to replace a pressure sensor on this unit and add 2 kilos of R410A gas.", 2000),
    ("నాకు 2 1/2 కిలోల గ్యాస్ కావాలి", 2500),
])
def test_transcripts_from_the_live_model(transcript, expected):
    assert grams(transcript) == expected


def test_inflected_telugu_units_are_weight_units():
    assert grams("3 కిలోలు") == 3000
    assert grams("3 కిలోల") == 3000


@pytest.mark.parametrize("phrase,expected", [
    ("Gas rendunnara kilo, three kaadu", 2500),
    ("రెండున్నర కిలో, మూడు కాదు", 2500),
    ("do kilo, teen nahi", 2000),
    ("2500 grams, 3 kilo kaadu", 2500),
])
def test_explicit_trailing_rejection_preserves_affirmative_quantity(phrase, expected):
    assert grams(phrase) == expected


@pytest.mark.parametrize("phrase", [
    "rendunnara kilo three kaadu",  # no boundary: direction is uncertain
    "rendunnara kilo, rendunnara kaadu",  # same quantity affirmed and rejected
    "rendunnara kilo, 2500 grams kaadu",
    "rendunnara kilo, three pieces kaadu",  # unrelated units
    "rendunnara kilo, three sensors kaadu",  # not an explicit quantity alternative
    "rendunnara kilo, kaadu",
    "rendunnara kilo, three, two kaadu",  # multiple alternatives
    "two kilo and one piece sensor, three kaadu",  # ambiguous affirmative side
])
def test_uncertain_trailing_rejections_still_clarify(phrase):
    clarifies(phrase)


@pytest.mark.parametrize("phrase", ["zero kg", "shunya kilo", "sunna gram", "సున్నా కిలో", "zero one kilo"])
def test_zero_amount_vocabulary_never_permits_zero_or_ambiguous_quantities(phrase):
    clarifies(phrase)
