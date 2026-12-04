"""Commands: `modes` (offline false-positive table), `mix` (synthetic noisy clips), `live` (capped
Gemini Live run), `score` (summary of a live result file).

    python -m eval.voice_accuracy.cli modes [--json out.json]
    python -m eval.voice_accuracy.cli mix --out DIR
    python -m eval.voice_accuracy.cli live --clips DIR --max-runs 120 --out results/live.json
    python -m eval.voice_accuracy.cli score results/live.json
"""
from __future__ import annotations

import argparse
import json
import sys

from eval.voice_accuracy import modes


def cmd_modes(args: argparse.Namespace) -> int:
    table = modes.run_quantity_modes()
    rows = {m.name: (m, table[m.name]) for m in modes.MODES}
    print(f"{'mode':20} {'risk':7} {'cases':>5} {'correct':>8} {'wrong':>6} {'ask':>4}")
    total = {"CORRECT": 0, "WRONG_ACCEPT": 0, "ASK": 0}
    for name, (info, counts) in rows.items():
        print(f"{name:20} {info.risk:7} {sum(counts.values()):>5} {counts['CORRECT']:>8} "
              f"{counts['WRONG_ACCEPT']:>6} {counts['ASK']:>4}")
        for k in total:
            total[k] += counts[k]
    parts, confirms = modes.run_part_cases(), modes.run_confirm_cases()
    print(f"{'part_names':20} {'high':7} {sum(parts.values()):>5} {parts['CORRECT']:>8} "
          f"{parts['WRONG_ACCEPT']:>6} {parts['ASK']:>4}")
    print(f"{'confirm_phrases':20} {'high':7} {sum(confirms.values()):>5} "
          f"{confirms['CORRECT']:>8} {confirms['WRONG_ACCEPT']:>6} {confirms['ASK']:>4}")
    print("total quantity wrong accepts:", total["WRONG_ACCEPT"], "of", sum(total.values()))
    if args.details:
        for case in modes.CASES:
            outcome = modes.judge(case)
            if outcome == "WRONG_ACCEPT":
                print("  WRONG", case.mode, repr(case.heard), modes.decide(case.heard)[1:3],
                      "truth", case.truth)
    if args.json:
        payload = {"quantity": table, "parts": parts, "confirm": confirms,
                   "layers": "with_magnitude" if modes._magnitude is not None else "baseline"}
        with open(args.json, "w") as f:
            json.dump(payload, f, indent=1, sort_keys=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="eval.voice_accuracy.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("modes")
    m.add_argument("--json")
    m.add_argument("--details", action="store_true")
    m.set_defaults(fn=cmd_modes)
    for name in ("mix", "live", "score"):
        sub.add_parser(name, add_help=False)
    args, rest = p.parse_known_args(argv)
    if args.cmd == "modes":
        return int(args.fn(args))
    from eval.voice_accuracy import live  # imported late: only `live` needs Google libraries
    return live.main(args.cmd, rest)


if __name__ == "__main__":
    sys.exit(main())
