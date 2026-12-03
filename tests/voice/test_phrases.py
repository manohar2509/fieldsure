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
