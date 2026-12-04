"""Read-back field matching and confirmation phrases (spec 9.2)."""
import pytest

from services.core.understanding.phrases import (
    canonical_text,
    matches_confirmation,
    readback_matches,
)


@pytest.mark.parametrize("text", [
    "haan confirm", "Haan, confirm.", "HAAN CONFIRM!", "avunu confirm", "yes confirm",
    "हाँ कन्फर्म", "అవును కన్ఫర్మ్",
])
def test_confirmation_phrases_are_accepted(text):
    assert matches_confirmation(text)


@pytest.mark.parametrize("text", [
    "haan", "confirm", "yes", "haan confirm nahi", "nahi haan confirm", "haan confirm no",
    "haan confirm kar do", "do kilo haan confirm", "haan confirm cancel", "wait haan confirm",
    "avunu confirm kaadu", "हाँ कन्फर्म नहीं", "", "haan confirm haan confirm",
])
def test_everything_else_is_rejected(text):
    assert not matches_confirmation(text)


def test_canonical_form_turns_words_into_digits_and_units_into_kg():
    assert canonical_text("Teen kilos, R410A!") == "3 kg r410a"
    assert canonical_text("2,500 grams") == "2500 g"
    assert canonical_text("३ किलो") == "3 kg"


def test_combining_marks_in_hindi_survive_canonicalising():
    assert canonical_text("हाँ, कन्फर्म!") == "हाँ कन्फर्म"


def test_the_read_back_must_contain_every_critical_field():
    spoken = "Replacing one pressure sensor and 3 kilos of R410A, no charge."
    assert readback_matches(spoken, ["r410a", "3 kg", "pressure sensor"])


def test_a_missing_or_wrong_field_fails():
    spoken = "3 kilos of R410A"
    assert not readback_matches(spoken, ["r410a", "pressure sensor"])
    assert not readback_matches(spoken, ["r410a", "2 kg"])


def test_alternatives_with_a_bar_are_any_of():
    assert readback_matches("3000 grams of R410A", ["r410a", "3 kg|3000 g"])
    assert not readback_matches("300 grams of R410A", ["r410a", "3 kg|3000 g"])


def test_a_field_must_match_whole_words():
    assert not readback_matches("13 kilos of R410A", ["3 kg"])


def test_nothing_to_check_never_matches():
    assert not readback_matches("anything at all", [])


@pytest.mark.parametrize("spoken", [
    "chhe hazaar chaar sau rupaye", "six thousand four hundred rupees",
    "छह हजार चार सौ रुपये", "aaru veyyi naalugu nooru రూపాయలు",
    "6 thousand 4 hundred rupees", "₹6,400",
])
def test_spoken_integer_amounts_use_the_same_number_parser(spoken):
    assert readback_matches(spoken, ["6400"])
    assert not readback_matches(spoken, ["6500"])


def test_currency_normalisation_preserves_part_identifiers_and_separate_quantities():
    assert canonical_text("R410A, PT-01, VRF-05, six thousand four hundred rupees") == (
        "r410a pt-01 vrf-05 6400")
    assert readback_matches("R410A 2 kilos. one PT-01. 6400 rupees", ["r410a", "2 kg", "1", "6400"])
    assert not readback_matches("R410A 2 kg, 6 4 0 0 rupees", ["6400"])
    assert not readback_matches("six hundred, four hundred rupees", ["6400"])
    assert not readback_matches("six hundred four hundred rupees", ["6400"])


def test_adjacent_sku_digit_tokens_are_never_combined_into_a_number():
    assert canonical_text("PT 20 5 R410A VRF 05") == "pt 20 5 r410a vrf 05"
    assert not readback_matches("PT 20 5", ["25"])


@pytest.mark.parametrize("spoken", ["zero", "shunya", "sunna", "शून्य", "సున్నా", "జీరో"])
def test_zero_remaining_estimate_is_critical_without_losing_released_amount(spoken):
    assert readback_matches("Released six thousand four hundred. Remaining estimate " + spoken,
                            ["6400", "0"])
    assert not readback_matches("Released six thousand four hundred. Remaining estimate one",
                                ["6400", "0"])
