"""Voice accuracy rules: each has a positive and at least one negative test."""
import random

import pytest

from eval.voice_accuracy import audio, modes
from services.core.understanding.echo import quantity_echo
from services.core.understanding.magnitude import (
    Ask,
    Plausible,
    check_magnitude,
    confusion_alternatives,
)
from services.core.understanding.numbers import Clarify, Quantity, parse_quantity
from services.core.understanding.phrases import matches_confirmation
from services.core.understanding.session_commands import session_command
from services.core.understanding.transcript import is_non_speech, strip_non_speech


def grams(text: str) -> int | None:
    q = parse_quantity(text)
    return q.qty if isinstance(q, Quantity) else None


# ---- spoken decimal point -----------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("two point five kilos of gas", 2500),
    ("2 point 5 kg", 2500),
    ("do point paanch kilo", 2500),
    ("two dot five kilo", 2500),
    ("zero point five kilo", 500),
    ("one point two five kilo", 1250),
    ("teen point do paanch kilo", 3250),
])
def test_spoken_decimal_is_read_whole(text, expected):
    assert grams(text) == expected


@pytest.mark.parametrize("text", [
    "point five kilo",  # nothing before the point
    "two point kilo",  # nothing after it
    "twenty five point five kilo",  # a multi-word whole part is not guessed
])
def test_unmergeable_decimal_asks_instead_of_dropping_a_part(text):
    assert isinstance(parse_quantity(text), Clarify)


# ---- "or" between quantities --------------------------------------------------------------

@pytest.mark.parametrize("text", ["teen ya char kilo", "3 kilo or 4 kilo", "తీన్ లేదా చార్ కిలో"])
def test_alternatives_are_never_picked(text):
    assert isinstance(parse_quantity(text), Clarify)


def test_words_that_only_look_like_or_do_not_block():
    assert grams("yaar 2 kilo gas") == 2000  # "yaar" is not "ya"


# ---- imperative "do" ----------------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("kar do 3 kilo gas", 3000),
    ("3 kilo gas kar do", 3000),
    ("do kilo gas kar do", 2000),
    ("gas daal do 2 kilo", 2000),
])
def test_imperative_do_is_not_the_number_two(text, expected):
    assert grams(text) == expected


def test_do_stays_two_when_a_unit_follows_it():
    assert grams("kar do kilo gas") == 2000  # ambiguous wording, still the old reading
    assert isinstance(parse_quantity("kuch kilo gas daal do"), Clarify)  # no number at all
    assert grams("de do kilo gas") == 2000  # "de" is not in the verb list: give two kilo


# ---- digit groups side by side ------------------------------------------------------------

def test_digit_groups_side_by_side_are_not_added():
    assert isinstance(parse_quantity("VRF 100 5 gram"), Clarify)
    assert isinstance(parse_quantity("100 2 kilo"), Clarify)


def test_one_number_and_ids_elsewhere_still_work():
    assert grams("VRF 05 par 2 kilo gas") == 2000
    assert grams("2 1/2 kg") == 2500
    assert grams("twenty five kilo") == 25000  # words may add
    assert grams("ek sau pachaas gram") == 150


# ---- spelling variants of sawa, paune, saadhe ---------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("Sava do kilo gas lagegi", 2250),  # Live wrote "Sava" for "sawa"
    ("saade teen kilo", 3500),
    ("pone do kilo", 1750),
    ("sawa do kilo", 2250),
])
def test_fraction_word_spellings(text, expected):
    assert grams(text) == expected


def test_a_fraction_word_with_nothing_after_it_asks():
    assert isinstance(parse_quantity("saade kilo"), Clarify)
    assert isinstance(parse_quantity("pone kilo"), Clarify)
    assert grams("sava kilo") == 1250  # "sawa" alone is one and a quarter, as before


# ---- non speech markers -------------------------------------------------------------------

def test_markers_are_removed():
    assert strip_non_speech("<no speech>{pause} 2 kilo [music]") == "2 kilo"
    assert is_non_speech("<no speech>{pause}") and is_non_speech("<noise>. ")


def test_real_words_and_numbers_are_kept():
    assert strip_non_speech("haan confirm") == "haan confirm"
    assert not is_non_speech("<noise> 2")


def test_confirmation_survives_markers_but_not_extra_words():
    assert matches_confirmation("haan confirm <no speech>{pause}")
    assert matches_confirmation("[noise] avunu confirm")
    assert not matches_confirmation("<no speech>{pause}")
    assert not matches_confirmation("haan confirm nahi <noise>")
    assert not matches_confirmation("<noise> haan")


def test_hindi_confirmation_with_anusvara_spelling():
    assert matches_confirmation("हां, कंफर्म।")  # what Live wrote in most runs
    assert matches_confirmation("हाँ कंफर्म")
    assert not matches_confirmation("हां कंफर्म नहीं")
    assert not matches_confirmation("कंफर्म")  # a bare confirm is not enough
    assert not matches_confirmation("हां")


def test_session_command_text_is_unchanged():
    assert session_command("end session") == "end"  # marker handling lives in the reducer proposal
    assert session_command("end session now") is None


def test_quantity_with_marker():
    assert grams("<no speech>{pause} 2 kilo") == 2000
    assert isinstance(parse_quantity("<no speech>{pause}"), Clarify)


# ---- magnitude ----------------------------------------------------------------------------

GAS = (1, 6000)


def q(text):
    out = parse_quantity(text)
    assert isinstance(out, Quantity)
    return out


def test_one_gram_of_gas_asks_and_offers_a_kilo():
    verdict = check_magnitude(q("1 gram"), *GAS)
    assert isinstance(verdict, Ask) and verdict.alternatives == (1000,)


def test_small_but_real_gram_amounts_pass():
    assert isinstance(check_magnitude(q("200 gram"), *GAS), Plausible)
    assert isinstance(check_magnitude(q("50 gram"), *GAS), Plausible)


def test_pieces_and_small_dose_parts_are_not_held_to_a_gram_floor():
    assert isinstance(check_magnitude(q("1 piece"), 1, 4), Plausible)
    assert isinstance(check_magnitude(q("10 gram"), 1, 500), Plausible)  # max below a kilo


def test_25_kilo_asks_with_2_5_kilo_as_the_alternative():
    verdict = check_magnitude(q("25 kilo"), *GAS)
    assert isinstance(verdict, Ask) and 2500 in verdict.alternatives


def test_normal_amounts_pass():
    assert isinstance(check_magnitude(q("2.5 kg"), *GAS), Plausible)
    assert isinstance(check_magnitude(q("6 kilo"), *GAS), Plausible)  # the top of the range


def test_confusion_alternatives_stay_in_range_and_exclude_the_value():
    alts = confusion_alternatives(25000, "g", *GAS)
    assert 25000 not in alts and all(1 <= a <= 6000 for a in alts)
    assert confusion_alternatives(3, "pc", 1, 4) == ()


# ---- echo ---------------------------------------------------------------------------------

def test_echo_spaces_digits_so_25_is_not_2_5():
    assert quantity_echo(q("2.5 kilo")) == "2 point 5 kilo, 2 5 0 0 gram"
    assert quantity_echo(q("25 kilo")).startswith("2 5 kilo")
    assert quantity_echo(q("2.5 kilo")) != quantity_echo(q("25 kilo"))


def test_echo_pieces_and_grams():
    assert quantity_echo(q("3 piece")) == "3 pieces"
    assert quantity_echo(q("200 gram")) == "2 0 0 gram"
    assert quantity_echo(q("2 kilo")) == "2 kilo, 2 0 0 0 gram"


# ---- the false-positive table (regression guard) --------------------------------------------

def test_known_modes_have_no_wrong_accepts_except_the_two_residuals():
    wrong = [c.heard for c in modes.CASES if modes.judge(c) == "WRONG_ACCEPT"]
    assert sorted(wrong) == ["four kilo gas", "six kilo gas"]  # in range, only the read-back sees


def test_controls_are_still_accepted():
    for c in modes.CASES:
        if c.heard in {"2.5 kg gas", "dhai kilo gas", "500 gram gas", "VRF 05 par 2 kilo gas"}:
            assert modes.judge(c) == "CORRECT", c.heard


def test_part_names_and_confirmations():
    assert modes.run_part_cases()["WRONG_ACCEPT"] == 0
    assert modes.run_confirm_cases()["WRONG_ACCEPT"] == 0


# ---- audio helpers ------------------------------------------------------------------------

def speechlike(n=16000):
    rng = random.Random(1)
    return [0.3 * rng.gauss(0, 1) * (1 if (i // 1600) % 2 == 0 else 0.0) for i in range(n)]


@pytest.mark.parametrize("snr", [20, 10, 5, 0])
@pytest.mark.parametrize("kind", audio.NOISE_KINDS)
def test_mix_reaches_the_requested_snr(kind, snr):
    speech = speechlike()
    noise = audio.make_noise(kind, len(speech), seed=3)
    mixed = audio.mix_at_snr(speech, noise, snr)
    assert abs(audio.measured_snr_db(speech, mixed) - snr) < 1.0


def test_noise_is_seeded():
    assert audio.make_noise("fan_broadband", 500, 1) == audio.make_noise("fan_broadband", 500, 1)
    assert audio.make_noise("fan_broadband", 500, 1) != audio.make_noise("fan_broadband", 500, 2)


def test_unknown_noise_kind_is_refused():
    with pytest.raises(ValueError):
        audio.make_noise("whistle", 10, 1)
