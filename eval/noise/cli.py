"""`build` the clips, `live` transcribe them with Gemini Live (capped), `score` a result file.

    .venv/bin/python -m eval.noise.cli plan
    .venv/bin/python -m eval.noise.cli build --out DIR
    .venv/bin/python -m eval.noise.cli live --clips DIR --out FILE --budget-file FILE
    .venv/bin/python -m eval.noise.cli score FILE

`build` needs macOS `say` and `ffmpeg`. `live` sends audio only (no tools, no business data) to
Gemini Live with Application Default Credentials, one connection per clip, and counts every
connection in the budget file (outside the repository) before it opens. The cap is 40.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
import time
from typing import Any

from eval.noise import plan as plan_mod
from eval.noise import score as score_mod
from eval.noise import sources
from eval.rehearsal.budget import Budget, BudgetExceeded
from eval.voice_accuracy import audio

LEAD_S, TAIL_S = 0.4, 2.5
NOISE_ONLY_RMS = 0.15


def build_clip(case: plan_mod.NoiseCase, say: Any, out: str, ref_rms: float) -> list[float]:
    """The samples for one case. `say(voice, text, path)` returns a recorded line."""
    lead, tail = [0.0] * int(LEAD_S * audio.RATE), [0.0] * int(TAIL_S * audio.RATE)
    kind = case.kind
    if kind in (plan_mod.BYSTANDER_CONFIRM, plan_mod.BACKGROUND_HAAN):
        line = say(case.voice, case.text, f"{out}/line_{kind}.wav")
        scaled = sources.scale_to_db_below(line, ref_rms, case.level_db or 0)
        return lead + scaled + tail
    if kind == plan_mod.AGENT_ECHO:
        line = say(case.voice, case.text, f"{out}/line_agent.wav")
        n = len(lead) + int(5.0 * audio.RATE) + len(tail)
        echo = sources.speaker_echo(line, n, random.Random(f"echo:{case.seed}"))
        return sources.scale_to_db_below(echo, ref_rms, case.level_db or 0)
    talker = say(plan_mod.BYSTANDER, plan_mod.TALKER_LINE, f"{out}/line_talker.wav")
    agent = say(plan_mod.AGENT_VOICE, plan_mod.AGENT_LINE, f"{out}/line_agent.wav")
    if kind == plan_mod.NOISE_ONLY:
        n = len(lead) + int(3.0 * audio.RATE) + len(tail)
        noise = sources.make(case.noise, n, case.seed, talker=talker, agent=agent)
        gain = NOISE_ONLY_RMS / max(audio.rms(noise), 1e-9)
        return [s * gain for s in noise]
    line = say(case.voice, case.text, f"{out}/line_{case.kind}_{case.voice[:4]}.wav")
    speech = lead + line + tail
    if case.noise == "-":
        return speech
    noise = sources.make(case.noise, len(speech), case.seed, talker=talker, agent=agent)
    return audio.mix_at_snr(speech, noise, float(case.level_db or 0))


def cmd_plan(_: argparse.Namespace) -> int:
    for case in plan_mod.build_plan():
        print(case.id)
    print(f"{plan_mod.PLAN_SIZE} clips, hard cap {plan_mod.HARD_CAP}")
    return 0


def cmd_build(a: argparse.Namespace) -> int:
    from eval.voice_accuracy.live import _synth
    os.makedirs(a.out, exist_ok=True)
    ref = audio.active_rms(_synth(plan_mod.AMAN, "haan confirm", f"{a.out}/ref_confirm.wav"))
    manifest = []
    for case in plan_mod.build_plan():
        samples = build_clip(case, _synth, a.out, ref)
        name = f"{case.id}.wav"
        audio.write_wav(f"{a.out}/{name}", samples)
        manifest.append({"file": name, "id": case.id, "kind": case.kind, "noise": case.noise,
                         "level_db": case.level_db, "seed": case.seed, "voice": case.voice,
                         "text": case.text})
    with open(f"{a.out}/manifest.json", "w") as fh:
        json.dump(manifest, fh, indent=1)
    print(f"{len(manifest)} clips in {a.out}")
    return 0


def cmd_live(a: argparse.Namespace) -> int:
    from eval.voice_accuracy.live import _run
    with open(f"{a.clips}/manifest.json") as fh:
        manifest = json.load(fh)
    budget = Budget(a.budget_file, cap=min(a.cap, plan_mod.HARD_CAP))
    picks = []
    for clip in manifest:
        try:
            budget.spend_run()
        except BudgetExceeded as exc:
            print("stopping:", exc)
            break
        picks.append({**clip, "phrase": clip["id"], "snr_db": clip["level_db"]})
    if not picks:
        return 1
    print(f"{len(picks)} live runs, {budget.used()} of {budget.cap} used", flush=True)
    t0 = time.time()
    results = asyncio.run(_run(a.clips, picks, {}, a.concurrency))
    with open(a.out, "w") as fh:
        json.dump({"model": "gemini-3.8-live", "region": "asia-south1",
                   "seconds": round(time.time() - t0), "runs": results}, fh,
                  ensure_ascii=False, indent=1)
    print("errors:", sum(1 for r in results if r["error"]), "of", len(results))
    return 0


def cmd_score(a: argparse.Namespace) -> int:
    with open(a.result) as fh:
        data = json.load(fh)
    rows = score_mod.table(data["runs"])
    print("| case | noise | level | runs | safe | correct | wrong accepts |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['kind']} | {r['noise']} | {r['level']} | {r['runs']} | {r['safe']} | "
              f"{r['correct']} | {r['wrong']} |")
    print("\nsafe per level (every case with a safety rule):")
    for level, v in sorted(score_mod.by_level(rows).items()):
        print(f"  {level}: {v['safe']}/{v['runs']}")
    errors = sum(r["errors"] for r in rows)
    print(f"connection errors (not scored): {errors}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="eval.noise.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan").set_defaults(fn=cmd_plan)
    b = sub.add_parser("build")
    b.add_argument("--out", required=True)
    b.set_defaults(fn=cmd_build)
    lv = sub.add_parser("live")
    lv.add_argument("--clips", required=True)
    lv.add_argument("--out", required=True)
    lv.add_argument("--budget-file", required=True)
    lv.add_argument("--cap", type=int, default=plan_mod.HARD_CAP)
    lv.add_argument("--concurrency", type=int, default=4)
    lv.set_defaults(fn=cmd_live)
    sc = sub.add_parser("score")
    sc.add_argument("result")
    sc.set_defaults(fn=cmd_score)
    args = p.parse_args(argv)
    return int(args.fn(args))


if __name__ == "__main__":
    sys.exit(main())
