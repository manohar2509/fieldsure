"""The server-written sentence for repeat-repair (R06) and authority (R08) flags."""
import pytest

from services.core.domain.contracts import RuleId
from services.core.voice.spoken_notes import say_aloud

NAMES = {"PT-01": "Sensor", "RF-410A": "Gas"}
R06 = {"rule": "R06", "message": "PT-01 was replaced on WO-4101, 19 days ago"}
R08 = {"rule": "R08", "message": "Visit charge exceeds technician authority"}


@pytest.mark.parametrize("language,expected", [
    ("hi-en", "Sensor 19 din pehle badla tha. Manager dekhega."),
    ("te-en", "Sensor 19 rojula kritham marchaaru. Manager chustaru."),
    ("en", "Sensor was replaced 19 days ago. Manager will check."),
    (None, "Sensor was replaced 19 days ago. Manager will check."),
    ("fr", "Sensor was replaced 19 days ago. Manager will check."),
])
def test_repeat_repair_sentence_in_each_language(language, expected):
    assert say_aloud([R06], NAMES, language) == expected


def test_authority_flag_alone_says_no_number():
    for language in ("hi-en", "te-en", "en"):
        text = say_aloud([R08], NAMES, language)
        assert text and not any(ch.isdigit() for ch in text) and "₹" not in text


@pytest.mark.parametrize("language", ["en", "hi-en", "te-en"])
def test_client_cap_block_overrides_manager_warning(language):
    from services.core.voice.spoken_notes import client_cap_block

    findings = [R08, {"rule": "R09", "severity": "block", "code": "CLIENT_CAP_EXCEEDED"}]
    assert say_aloud(findings, NAMES, language) == client_cap_block(language)
    assert "Manager" not in say_aloud(findings, NAMES, language)


def test_other_blocks_do_not_announce_manager_approval():
    assert say_aloud([R08, {"severity": "block", "code": "INSUFFICIENT_STOCK"}], NAMES, "en") is None


def test_both_flags_make_two_sentences_in_order():
    assert say_aloud([R08, R06], NAMES, "hi-en") == (
        "Sensor 19 din pehle badla tha. Manager dekhega. "
        "Yeh aapki limit se upar hai. Manager approve karega.")


@pytest.mark.parametrize("findings", [
    [],
    [{"rule": "R04", "message": "PT-01: covered"}],
    [{"rule": "R05", "message": "PT-01: coverage needs manager review"}],
    [{"rule": "R07", "message": "Other sources for PT-01"}],
])
def test_no_flag_means_no_sentence(findings):
    assert say_aloud(findings, NAMES, "hi-en") is None


@pytest.mark.parametrize("message", ["PT-01 was replaced recently", "", "replaced 19 days ago"])
def test_unreadable_facts_are_never_guessed(message):
    assert say_aloud([{"rule": "R06", "message": message}], NAMES, "en") is None


def test_same_day_and_one_day_wording():
    same = {"rule": "R06", "message": "PT-01 was replaced on WO-1, 0 days ago"}
    one = {"rule": "R06", "message": "PT-01 was replaced on WO-1, 1 days ago"}
    assert say_aloud([same], NAMES, "en") == "Sensor was replaced today. Manager will check."
    assert say_aloud([one], NAMES, "en") == "Sensor was replaced 1 day ago. Manager will check."
    assert say_aloud([same], NAMES, "hi-en").startswith("Sensor aaj badla tha")


def test_only_the_newest_repair_of_a_part_and_two_parts_are_spoken():
    findings = [
        {"rule": "R06", "message": "PT-01 was replaced on WO-1, 40 days ago"},
        {"rule": "R06", "message": "PT-01 was replaced on WO-2, 19 days ago"},
        {"rule": "R06", "message": "RF-410A was replaced on WO-3, 30 days ago"},
        {"rule": "R06", "message": "PT-09 was replaced on WO-4, 50 days ago"},
    ]
    text = say_aloud(findings, NAMES, "en")
    assert text == ("Sensor was replaced 19 days ago. Manager will check. "
                    "Gas was replaced 30 days ago. Manager will check.")


def test_the_sentence_has_no_ids_codes_or_long_sentences():
    text = say_aloud([R06, R08], NAMES, "te-en")
    assert text and "WO-" not in text and "R06" not in text and "R08" not in text
    assert all(len(s.split()) <= 12 for s in text.split(". "))


def test_the_parser_matches_what_the_rule_engine_writes():
    from services.core.domain.contracts import DraftBody, DraftLine
    from services.core.domain.rules.evaluate import Snapshot, evaluate

    snap = Snapshot(
        limits={"PT-01": (1, 5)}, fitted={"PT-01"}, stock={("W", "PT-01"): 9},
        sources={"W": "depot"}, tech_cap_paise=10**9, client_cap_paise=10**9,
        committed_paise=0, history={"PT-01": [("WO-4101", 19)]})
    body = DraftBody(work_order_id="WO-1", lines=[DraftLine(
        part_id="PT-01", qty=1, warehouse_id="W", coverage="covered", billable=False)])
    findings = [f.model_dump(mode="json") for f in evaluate(body, snap)]
    assert any(f["rule"] == RuleId.R06.value for f in findings)
    assert say_aloud(findings, NAMES, "en") == "Sensor was replaced 19 days ago. Manager will check."
