"""Run the demo rehearsal against a deployed FieldSure.

    python -m eval.rehearsal.cli --out DIR --budget-file FILE [--runs 1] [--disconnect-at drafting]

Every voice socket counts against the budget file (cap 30). Needs macOS `say` and `ffmpeg`, and a
deployment with demo login on (staging). The clips go in `--clips`, outside the repository.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import os
import sys
import time
from typing import Any

from eval.rehearsal import speech
from eval.rehearsal.api import Api
from eval.rehearsal.budget import Budget
from eval.rehearsal.scenario import Report, Run
from eval.rehearsal.voice import VoiceClient

STAGING_WEB = "https://fieldsure-web-staging-xp27dk4rhq-el.a.run.app"


class LiveWorld:
    def __init__(self, api: Api, budget: Budget, clips: str) -> None:
        self.api, self.budget, self.clips = api, budget, clips
        self._pcm: dict[str, bytes] = {}

    def pcm(self, line_id: str) -> bytes:
        if line_id not in self._pcm:
            self._pcm[line_id] = speech.synth(speech.LINES[line_id], self.clips)
        return self._pcm[line_id]

    async def open_voice(self, work_order_id: str) -> VoiceClient:
        n = self.budget.spend_run()
        print(f"  live voice run {n} of {self.budget.cap}", flush=True)
        v = VoiceClient(self.api.ws_url, self.api.token("T-17"), work_order_id)
        await v.open()
        return v


def to_json(report: Report) -> dict[str, Any]:
    out = dataclasses.asdict(report)
    out["passed"] = report.passed
    return out


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--base", default=STAGING_WEB)
    p.add_argument("--out", required=True)
    p.add_argument("--clips", default=None)
    p.add_argument("--budget-file", required=True)
    p.add_argument("--cap", type=int, default=30)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--cleanup", metavar="WORK_ORDER",
                   help="cancel what is still reserved on this work order by voice, then stop")
    p.add_argument("--expect-erp-sync", action="store_true",
                   help="fail the ERP beat unless the row reaches SYNCED (needs the worker)")
    p.add_argument("--disconnect-at", choices=["drafting", "awaiting"], default="drafting")
    a = p.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    world = LiveWorld(Api(a.base), Budget(a.budget_file, a.cap), a.clips or f"{a.out}/clips")
    for line in speech.LINES:
        world.pcm(line)
    if a.cleanup:
        from eval.rehearsal.scenario import cleanup_work_order
        left = asyncio.run(cleanup_work_order(world, a.cleanup))
        print(f"cleanup of {a.cleanup}: {left} reservation line(s) still open, "
              f"budget {world.budget.summary()}")
        return 1 if left else 0
    failed = 0
    for i in range(a.runs):
        stamp = time.strftime("%H%M%S")
        print(f"run {i + 1} of {a.runs}, disconnect at {a.disconnect_at}", flush=True)
        run = Run(world, disconnect_at=a.disconnect_at, key=f"rehearsal-{stamp}-{i}",
                  expect_erp_sync=a.expect_erp_sync)
        report = asyncio.run(run.go())
        with open(f"{a.out}/run-{stamp}-{i + 1}.json", "w") as fh:
            json.dump(to_json(report), fh, ensure_ascii=False, indent=1)
        print(f"run {i + 1}: {'PASS' if report.passed else 'FAIL'} on {report.work_order}, "
              f"{report.voice_sessions} sessions, {report.agent_words} agent words, "
              f"budget {world.budget.summary()}", flush=True)
        failed += 0 if report.passed else 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
