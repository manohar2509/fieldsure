"""S1b: the server-written waiting sentence reaches the resume turn (CR37)."""
import json

from services.core.domain.procurement import PartLine, waiting_note
from services.core.voice.socket import resume_summary


def test_resume_says_the_waiting_sentence_and_does_not_complete():
    note = waiting_note([PartLine("Pressure transducer", "ordered", 2, 3)], "en")
    ctx = {"work_order": {"status": "authorised"}, "phase": "IDLE", "waiting_note": note}
    text = resume_summary(json.dumps(ctx), "connect", "en")
    assert note in text and "Do not complete the job" in text


def test_resume_without_a_waiting_part_says_nothing_about_it():
    text = resume_summary(
        json.dumps({"work_order": {"status": "authorised"}, "phase": "IDLE"}), "connect", "en")
    assert "Do not complete the job" not in text
