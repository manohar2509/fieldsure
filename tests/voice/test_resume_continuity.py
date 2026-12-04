"""Unit tests for state-aware resume_summary, language examples and turn continuity."""
from __future__ import annotations

import json

from services.core.voice.socket import resume_summary


def test_resume_summary_branches_on_work_order_and_phase():
    completed = resume_summary(json.dumps({"work_order": {"status": "completed"}}), "connect", "en")
    assert "ALREADY COMPLETED" in completed
    assert "NEVER ask to add parts" in completed

    awaiting = resume_summary(
        json.dumps({"work_order": {"status": "open"}, "phase": "AWAITING_APPROVAL"}),
        "connect",
        "te-en",
    )
    assert "waiting for manager approval" in awaiting

    approved = resume_summary(
        json.dumps({"work_order": {"status": "open"}, "phase": "APPROVED"}),
        "connect",
        "en",
    )
    assert "ALREADY APPROVED" in approved
    assert "prepare_confirmation" in approved

    authorised = resume_summary(
        json.dumps({"work_order": {"status": "authorised"}, "phase": "IDLE"}),
        "connect",
        "en",
    )
    assert "ALREADY AUTHORISED" in authorised

    drafting = resume_summary(
        json.dumps(
            {
                "work_order": {"status": "open"},
                "phase": "DRAFTING",
                "draft": {"lines": [{"part_id": "RF-410A", "qty": 1000}]},
            }
        ),
        "connect",
        "hi-en",
    )
    assert "Resuming an existing draft with 1 item(s)" in drafting


def test_resume_summary_te_en_uses_telugu_examples_and_includes_recent_turns():
    text = resume_summary(
        json.dumps({"work_order": {"status": "open"}, "phase": "IDLE"}),
        "connect",
        "te-en",
        recent_turns=[
            {"speaker": "user", "text": "2 kg gas kavali"},
            {"speaker": "model", "text": "Sare, 2 kg R410A add chesanu."},
        ],
    )
    assert "Telugu with English technical terms" in text
    assert "Sare, valve theesesa." in text
    assert "Stock dekh raha hoon." not in text
    assert "Recent conversation on this work order:" in text
    assert "user: 2 kg gas kavali" in text
