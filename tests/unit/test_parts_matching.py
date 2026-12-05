"""Pure part matching: only exact names resolve, anything looser is a question."""
import pytest

from services.core.domain.results import PartInfo
from services.core.domain.rules.parts import match_part, normalise


def part(pid, name, unit="pc"):
    return PartInfo(part_id=pid, name=name, unit=unit, min_qty=1, max_qty=4)


PARTS = {p.part_id: p for p in [
    part("PT-01", "Pressure transducer"), part("EV-01", "Expansion valve"),
    part("RF-410A", "R410A refrigerant gas", "g"), part("PT-S", "Pressure transducer (suction)"),
    part("PT-D", "Pressure transducer (discharge)"),
]}
ALIASES = [
    ("pressure sensor", "PT-01"), ("pressure sensor", "PT-S"), ("pressure sensor", "PT-D"),
    ("valve", "EV-01"), ("gas", "RF-410A"), ("suction sensor", "PT-S"),
]
VRF_02, VRF_05 = {"PT-01", "EV-01", "RF-410A"}, {"PT-S", "PT-D", "RF-410A"}


def ids(result):
    return [c.part_id for c in result.candidates]


@pytest.mark.parametrize("raw,expected", [
    ("  GAS!  ", "gas"), ("Pressure   Wala-Sensor", "pressure wala sensor"),
    ("R410A", "r410a"), ("?!", ""), ("गैस, भाई", "गैस भाई"),
    ("గ్యాస్ కావాలి!", "గ్యాస్ కావాలి"),
])
def test_normalise(raw, expected):
    assert normalise(raw) == expected


def test_exact_alias_resolves_to_one_part():
    r = match_part("gas", PARTS, ALIASES, VRF_02)
    assert r.status == "resolved" and ids(r) == ["RF-410A"]


def test_part_id_and_part_name_resolve():
    assert ids(match_part("ev 01", PARTS, ALIASES, VRF_02)) == ["EV-01"]
    assert ids(match_part("expansion valve", PARTS, ALIASES, VRF_02)) == ["EV-01"]


def test_one_name_for_two_parts_is_a_question_on_the_asset_that_has_both():
    r = match_part("pressure sensor", PARTS, ALIASES, VRF_05)
    assert r.status == "ambiguous" and ids(r) == ["PT-D", "PT-S"]


def test_the_same_name_resolves_on_the_asset_with_one_sensor():
    r = match_part("pressure sensor", PARTS, ALIASES, VRF_02)
    assert r.status == "resolved" and ids(r) == ["PT-01"]


def test_a_known_name_for_a_part_that_is_not_fitted_is_unknown():
    r = match_part("valve", PARTS, ALIASES, VRF_05)
    assert r.status == "unknown" and "not fitted" in r.message


def test_loose_words_are_ambiguous_never_resolved():
    r = match_part("sensor", PARTS, ALIASES)  # no equipment given: every sensor matches
    assert r.status == "ambiguous" and set(ids(r)) == {"PT-01", "PT-S", "PT-D"}
    assert ids(match_part("sensor", PARTS, ALIASES, VRF_02)) == ["PT-01"]


def test_no_match_and_empty_input_are_unknown():
    assert match_part("compressor", PARTS, ALIASES).status == "unknown"
    assert match_part(" ?! ", PARTS, ALIASES).status == "unknown"


def test_generic_catalogue_name_offers_fitted_variants_instead_of_rejecting_them():
    result = match_part("pressure transducer", PARTS, ALIASES, VRF_05)
    assert result.status == "ambiguous" and ids(result) == ["PT-D", "PT-S"]
    for candidate in result.candidates:
        chosen = match_part(candidate.name, PARTS, ALIASES, VRF_05)
        assert chosen.status == "resolved" and ids(chosen) == [candidate.part_id]


@pytest.mark.parametrize("spoken,pid", [
    ("RF-410A refrigerant gas", "RF-410A"),
    ("RF-410A R410A refrigerant gas", "RF-410A"),
    ("PT-01 Pressure transducer", "PT-01"),
])
def test_part_id_followed_by_its_name_resolves(spoken, pid):
    result = match_part(spoken, PARTS, ALIASES, VRF_02)
    assert result.status == "resolved" and ids(result) == [pid]


@pytest.mark.parametrize("spoken", ["PT-01", "PT-01 Pressure transducer",
                                         "RF-410A R32 gas", "PT-S discharge sensor"])
def test_explicit_wrong_sku_or_conflicting_description_never_selects_another_part(spoken):
    assert match_part(spoken, PARTS, ALIASES, VRF_05).status == "unknown"
