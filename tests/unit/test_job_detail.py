"""Job detail validation and the SLA table (CR36). Pure functions, no database."""
from datetime import UTC, datetime, timedelta

import pytest

from services.core.domain import job_detail as jd

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize(("priority", "hours"),
                         [("urgent", 4), ("high", 8), ("normal", 24), ("low", 72)])
def test_sla_due_time_follows_priority(priority, hours):
    assert jd.sla_due_at(T0, priority) == T0 + timedelta(hours=hours)


def test_sla_unknown_priority_falls_back_to_normal():
    assert jd.sla_due_at(T0, "weird") == T0 + timedelta(hours=24)


def test_symptom_is_trimmed_and_bounded():
    assert jd.clean_text("symptom", "  Unit trips on pressure  ") == "Unit trips on pressure"
    for bad in ("four", "x" * 501):
        with pytest.raises(jd.InvalidDetail):
            jd.clean_text("symptom", bad)
    assert jd.clean_text("symptom", "x" * 500) == "x" * 500


def test_blank_optional_text_means_not_set():
    assert jd.clean_text("site_name", "   ") is None
    assert jd.clean_text("contact_name", None) is None


def test_site_limits():
    assert jd.clean_text("site_name", "a" * 200)
    assert jd.clean_text("site_address", "a" * 400)
    with pytest.raises(jd.InvalidDetail):
        jd.clean_text("site_name", "a" * 201)
    with pytest.raises(jd.InvalidDetail):
        jd.clean_text("site_address", "a" * 401)


@pytest.mark.parametrize("phone", ["+91 555 010 4412", "555-0100", "5550100"])
def test_phone_accepts_digits_spaces_plus_dash(phone):
    assert jd.clean_text("contact_phone", phone) == phone


@pytest.mark.parametrize("phone", ["12345", "call me maybe", "555 010 (4412)", "1" * 21, "+"])
def test_phone_rejects_other_input_without_echoing_it(phone):
    with pytest.raises(jd.InvalidDetail) as err:
        jd.clean_text("contact_phone", phone)
    assert phone not in str(err.value)


def test_schedule_from_must_be_before_to():
    jd.check_schedule(T0, T0 + timedelta(hours=1))
    jd.check_schedule(None, T0)
    for end in (T0, T0 - timedelta(hours=1)):
        with pytest.raises(jd.InvalidDetail):
            jd.check_schedule(T0, end)


def test_clean_details_returns_only_the_fields_sent():
    assert jd.clean_details({"site_name": " Plant "}) == {"site_name": "Plant"}
