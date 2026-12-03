"""Pick the ERP adapter from the environment: ERP_MODE is `fake` (default) or `erpnext`."""
from __future__ import annotations

import os
from collections.abc import Mapping

from services.worker.erp.base import ErpAdapter
from services.worker.erp.erpnext import ErpNextAdapter
from services.worker.erp.fake import FakeErpAdapter


def make_adapter(env: Mapping[str, str] | None = None) -> ErpAdapter:
    env = os.environ if env is None else env
    mode = env.get("ERP_MODE", "fake")
    if mode == "fake":
        return FakeErpAdapter()
    if mode == "erpnext":
        missing = [name for name in ("ERP_BASE_URL", "ERP_API_KEY", "ERP_API_SECRET")
                   if not env.get(name)]
        if missing:
            raise RuntimeError(f"ERP_MODE=erpnext needs {', '.join(missing)}")
        return ErpNextAdapter(env["ERP_BASE_URL"], env["ERP_API_KEY"], env["ERP_API_SECRET"])
    raise RuntimeError(f"ERP_MODE must be fake or erpnext, not {mode!r}")
