"""Manual baseline comparison logger and summary (spec 13.2).

Records paired manual form+coordinator tasks (active technician time, elapsed time,
hand-offs, incorrect records) without fabricating unmeasured numbers.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class ManualRun:
    task_id: str
    work_order_id: str
    active_tech_seconds: float
    elapsed_seconds: float
    handoffs: int
    incorrect_record: bool


def summarize_manual(runs: Sequence[ManualRun]) -> dict[str, object]:
    n = len(runs)
    if n == 0:
        return {
            "n_tasks": 0,
            "avg_active_tech_seconds": None,
            "avg_elapsed_seconds": None,
            "avg_handoffs": None,
            "incorrect_records": 0,
        }
    return {
        "n_tasks": n,
        "avg_active_tech_seconds": round(sum(r.active_tech_seconds for r in runs) / n, 2),
        "avg_elapsed_seconds": round(sum(r.elapsed_seconds for r in runs) / n, 2),
        "avg_handoffs": round(sum(r.handoffs for r in runs) / n, 2),
        "incorrect_records": sum(r.incorrect_record for r in runs),
    }


def append_manual_run(path: Path, run: ManualRun) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(asdict(run)) + "\n")
