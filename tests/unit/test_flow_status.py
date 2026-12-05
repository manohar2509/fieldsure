import pytest

from services.core.domain.flow_status import tap_only_line, where_am_i
from services.core.domain.state.phase import Phase


@pytest.mark.parametrize("language", ["en", "hi-en", "te-en"])
def test_every_phase_has_a_line_in_every_language(language):
    for phase in Phase:
        line = where_am_i(phase, 3, language)
        assert line and "{" not in line
    assert "3" in where_am_i(Phase.AWAITING_APPROVAL, 3, language)
    assert tap_only_line(language)


def test_unknown_language_falls_back_to_english_and_unknown_phase_reads_closed():
    assert where_am_i(Phase.DRAFTING, 2, "xx") == "Drafting, version 2."
    assert where_am_i("NOPE", 2) == "This draft is closed."
