"""Pick the ERP adapter from the environment: ERP_MODE is `fake` (default) or `erpnext`."""
from __future__ import annotations

import json
import os
from collections.abc import Mapping

from services.worker.erp.base import ErpAdapter
from services.worker.erp.erpnext import ErpAccounts, ErpNextAdapter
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
        try:
            bindings = json.loads(env.get("ERP_RESERVATION_BINDINGS_JSON", "{}"))
        except ValueError as err:
            raise RuntimeError("ERP_RESERVATION_BINDINGS_JSON must be a JSON object") from err
        if not isinstance(bindings, dict):
            raise RuntimeError("ERP_RESERVATION_BINDINGS_JSON must be a JSON object")
        try:
            wh_map = json.loads(env.get("ERP_WAREHOUSE_MAP_JSON", "{}"))
        except ValueError as err:
            raise RuntimeError("ERP_WAREHOUSE_MAP_JSON must be a JSON object") from err
        if not isinstance(wh_map, dict):
            raise RuntimeError("ERP_WAREHOUSE_MAP_JSON must be a JSON object")
        for key, binding in bindings.items():
            if isinstance(binding, dict) and isinstance(binding.get("warehouse"), str):
                parts = key.split(":", 2)
                if len(parts) == 3 and parts[2] not in wh_map:
                    wh_map[parts[2]] = binding["warehouse"]
        return ErpNextAdapter(env["ERP_BASE_URL"], env["ERP_API_KEY"], env["ERP_API_SECRET"],
                              reservation_bindings=bindings, warehouse_map=wh_map,
                              accounts=ErpAccounts.from_env(env))
    raise RuntimeError(f"ERP_MODE must be fake or erpnext, not {mode!r}")
