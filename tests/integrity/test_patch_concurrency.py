"""Two sessions patching at once: the work-order lock makes one win."""

import pytest

from services.core.db import seed
from services.core.domain.contracts import (
    DraftLine,
    ErrorCode,
    ToolError,
)
from services.core.domain.state.fences import InMemoryFences
from tests.integrity.helpers import one, patch

pytestmark = pytest.mark.integrity


def test_two_sessions_creating_a_draft_at_once_make_exactly_one(engine):
    """Both calls lock the work order first, so the second one sees the first one's draft."""
    import threading

    with engine.begin() as c:
        seed.reset(c)
    f = InMemoryFences()
    f.open_session("T-17", "s1")
    results, start = [], threading.Barrier(2)

    def worker():
        start.wait()
        with engine.begin() as c:
            results.append(patch(c, f, add=[DraftLine(part_id="PT-01", qty=1)]))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    ok = [r for r in results if getattr(r, "ok", False) and not isinstance(r, ToolError)]
    stale = [r for r in results if isinstance(r, ToolError)]
    assert len(ok) == 1 and len(stale) == 1 and stale[0].code is ErrorCode.STALE_VERSION
    with engine.connect() as c:
        assert one(c, "SELECT count(*) FROM drafts WHERE work_order_id = 'WO-4412'")[0] == 1
