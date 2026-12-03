"""Real PostgreSQL ablation test (spec 13.2)."""

import pytest

from eval.ablation import run_ablation

pytestmark = pytest.mark.integrity


def test_direct_tool_ablation_on_real_postgres(engine):
    result = run_ablation(engine)
    assert result.fieldsure_unauthorized_commits == 0
    assert result.baseline_unauthorized_commits == 1
    assert result.fieldsure_duplicate_reservations == 0
    assert result.baseline_duplicate_reservations == 1
