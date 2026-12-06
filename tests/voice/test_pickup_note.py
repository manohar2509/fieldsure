"""S1c: the server-written pick-up sentence reaches the resume turn and the job context."""
import json

from services.core.domain.pickup_note import COLLECTED, collect_line
from services.core.voice.socket import resume_summary


def test_the_sentence_exists_in_every_language_and_names_the_part():
    for language in ("en", "hi-en", "te-en"):
        assert "Pressure transducer" in collect_line(["Pressure transducer"], language)
        assert COLLECTED[language]
    assert collect_line(["A", "B"], "xx") == collect_line(["A", "B"], "en")


def test_resume_says_the_pickup_sentence_and_names_the_tool():
    ctx = {"work_order": {"status": "authorised"}, "phase": "IDLE",
           "pickup_note": collect_line(["Pressure transducer"], "en")}
    text = resume_summary(json.dumps(ctx), "connect", "en")
    assert ctx["pickup_note"] in text and "confirm_pickup" in text


def test_resume_without_a_part_to_collect_says_nothing_about_it():
    text = resume_summary(
        json.dumps({"work_order": {"status": "authorised"}, "phase": "IDLE"}), "connect", "en")
    assert "confirm_pickup" not in text
