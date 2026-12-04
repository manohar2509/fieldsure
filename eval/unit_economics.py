"""Cost per transaction, time saved and ROI at scale, recomputed from one JSON of inputs.

    python -m eval.unit_economics table eval/unit_economics_inputs.json [--scenario NAME]
    python -m eval.unit_economics beats REPORT.json CORE.log [--price-file INPUTS.json]

`table` prints the markdown tables in docs/strategy/unit-economics.md. `beats` cuts the per-socket
usage trace that Core writes (`VOICE_USAGE_TRACE=1`, logger `fieldsure.usage`) by the beats of a
rehearsal report, so one run shows tokens and cost by step. Nothing here calls Gemini or the
network. Money is USD as float for this estimate only; the product itself keeps integer paise.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

TOKEN_KEYS = ("prompt_text", "prompt_audio", "output_text", "output_audio", "thoughts")
# Which price each counter is billed at. Thinking tokens are billed as output text.
PRICE_KEY = {"prompt_text": "text_in", "prompt_audio": "audio_in", "output_text": "text_out",
             "output_audio": "audio_out", "thoughts": "text_out"}
HOURS_PER_MONTH = 730


def token_cost_usd(tokens: dict[str, int], prices: dict[str, float]) -> float:
    """`prices` are USD per 1,000,000 tokens by `text_in`, `audio_in`, `text_out`, `audio_out`."""
    return sum(tokens.get(k, 0) * prices[PRICE_KEY[k]] for k in TOKEN_KEYS) / 1_000_000


def run_cost_usd(session_s: float, run: dict[str, float]) -> float:
    """Cloud Run request-billed compute while a voice socket is open (CPU and memory)."""
    return session_s * (run["vcpu"] * run["usd_per_vcpu_s"] + run["gib"] * run["usd_per_gib_s"])


def scenario_cost(scenario: dict[str, Any], inputs: dict[str, Any]) -> dict[str, float]:
    gemini = token_cost_usd(scenario["tokens"], inputs["prices_usd_per_m_tokens"])
    run = run_cost_usd(scenario["session_s"], inputs["cloud_run"])
    total = gemini + run
    return {"gemini_usd": gemini, "run_usd": run, "total_usd": total,
            "total_inr": total * inputs["usd_inr"]}


def fixed_monthly_usd(items: list[dict[str, Any]]) -> float:
    return sum(i["usd_per_hour"] * HOURS_PER_MONTH if "usd_per_hour" in i else i["usd_per_month"]
               for i in items)


def minutes_saved(inputs: dict[str, Any]) -> dict[str, float]:
    """Technician minutes per transaction: manual path minus FieldSure path, low and high."""
    t = inputs["time"]
    manual_lo = sum(v["low"] for v in t["manual_minutes"].values())
    manual_hi = sum(v["high"] for v in t["manual_minutes"].values())
    voice_lo, voice_hi = t["fieldsure_minutes"]["low"], t["fieldsure_minutes"]["high"]
    return {"manual_low": manual_lo, "manual_high": manual_hi, "voice_low": voice_lo,
            "voice_high": voice_hi, "saved_low": manual_lo - voice_hi,
            "saved_high": manual_hi - voice_lo}


def scale_rows(inputs: dict[str, Any]) -> list[dict[str, float]]:
    s = inputs["scale"]
    scn = inputs["scenarios"][s["scenario"]]
    unit = scenario_cost(scn, inputs)
    inr_per_min = inputs["labour"]["loaded_inr_per_hour"] / 60
    saved = minutes_saved(inputs)
    rows = []
    for tier in s["tiers"]:
        txns = tier["technicians"] * s["transactions_per_technician_per_day"] * s["working_days"]
        fixed = fixed_monthly_usd(tier["fixed_monthly"]) * inputs["usd_inr"]
        variable = txns * unit["total_inr"]
        cloud = fixed + variable
        row = {"technicians": tier["technicians"], "transactions_per_month": txns,
               "cost_per_txn_inr": unit["total_inr"], "variable_inr": variable,
               "fixed_inr": fixed, "cloud_inr": cloud,
               "cloud_inr_per_txn_all_in": cloud / txns}
        for end in ("low", "high"):
            gain = txns * saved[f"saved_{end}"] * inr_per_min
            row[f"labour_saved_{end}_inr"] = gain
            row[f"net_{end}_inr"] = gain - cloud
            row[f"cloud_share_of_saving_{end}"] = cloud / gain if gain > 0 else float("inf")
        # smallest saving per transaction (minutes) at which the cloud bill is paid for
        row["break_even_minutes_per_txn"] = cloud / txns / inr_per_min
        # transactions per month needed to cover the fixed bill at the low saving
        per_txn_margin = saved["saved_low"] * inr_per_min - unit["total_inr"]
        row["break_even_txns_per_month_low"] = (fixed / per_txn_margin
                                                if per_txn_margin > 0 else float("inf"))
        rows.append(row)
    return rows


def render(inputs: dict[str, Any]) -> str:
    out: list[str] = []
    out.append("| Scenario | Gemini USD | Cloud Run USD | Total USD | Total INR |")
    out.append("|---|---|---|---|---|")
    for name, scn in inputs["scenarios"].items():
        c = scenario_cost(scn, inputs)
        out.append(f"| {name} | {c['gemini_usd']:.3f} | {c['run_usd']:.4f} | "
                   f"{c['total_usd']:.3f} | {c['total_inr']:.1f} |")
    sv = minutes_saved(inputs)
    out += ["", f"Technician minutes per transaction: manual {sv['manual_low']:.0f} to "
            f"{sv['manual_high']:.0f}, FieldSure {sv['voice_low']:.1f} to {sv['voice_high']:.1f}, "
            f"saved {sv['saved_low']:.1f} to {sv['saved_high']:.1f}.", ""]
    out.append("| Technicians | Transactions per month | Variable INR | Fixed INR | Cloud INR | "
               "Cloud INR per txn | Labour saved INR (low to high) | Cloud share of saving | "
               "Break-even minutes per txn |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for r in scale_rows(inputs):
        out.append(
            f"| {r['technicians']:,} | {r['transactions_per_month']:,.0f} | "
            f"{r['variable_inr']:,.0f} | {r['fixed_inr']:,.0f} | {r['cloud_inr']:,.0f} | "
            f"{r['cloud_inr_per_txn_all_in']:.1f} | "
            f"{r['labour_saved_low_inr']:,.0f} to {r['labour_saved_high_inr']:,.0f} | "
            f"{r['cloud_share_of_saving_high']:.1%} to {r['cloud_share_of_saving_low']:.1%} | "
            f"{r['break_even_minutes_per_txn']:.2f} |")
    return "\n".join(out)


# ---- cutting a measured run by beat ---------------------------------------------------------

def read_usage_records(path: str) -> list[dict[str, Any]]:
    records = []
    with open(path) as fh:
        for line in fh:
            if line.startswith("fieldsure.usage "):
                records.append(json.loads(line.split(" ", 1)[1]))
    return records


def beat_tokens(report: dict[str, Any], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tokens, tool calls and model turns per beat. A trace row belongs to the latest beat that
    had started at its wall time. Records of other work orders are ignored."""
    beats = sorted(report["beats"], key=lambda b: b["started_at"])
    rows = [{"name": b["name"], "seconds": b["seconds"], "tool_calls": 0, "turns": 0,
             "tokens": dict.fromkeys(TOKEN_KEYS, 0)} for b in beats]
    for rec in records:
        if rec.get("work_order_id") != report["work_order"]:
            continue
        for session in rec["sessions"]:
            for ev in session.get("trace", []):
                idx = max((i for i, b in enumerate(beats) if b["started_at"] <= ev["wall"]),
                          default=None)
                if idx is None:
                    continue
                if ev["k"] == "usage":
                    for k in TOKEN_KEYS:
                        rows[idx]["tokens"][k] += ev[k]
                elif ev["k"] == "tool":
                    rows[idx]["tool_calls"] += 1
                else:
                    rows[idx]["turns"] += 1
    return rows


def sum_tokens(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {k: sum(r["tokens"][k] for r in rows) for k in TOKEN_KEYS}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("table")
    t.add_argument("inputs")
    t.add_argument("--scenario", help="price the scale table with this scenario instead")
    b = sub.add_parser("beats")
    b.add_argument("report")
    b.add_argument("log")
    b.add_argument("--price-file", default="eval/unit_economics_inputs.json")
    a = p.parse_args(argv)
    if a.cmd == "table":
        with open(a.inputs) as fh:
            data = json.load(fh)
        if a.scenario:
            data["scale"]["scenario"] = a.scenario
        print(render(data))
        return 0
    with open(a.report) as fh:
        report = json.load(fh)
    with open(a.price_file) as fh:
        prices = json.load(fh)["prices_usd_per_m_tokens"]
    rows = beat_tokens(report, read_usage_records(a.log))
    print("| Beat | s | tools | model turns | text in | audio in | text out | audio out | "
          "thoughts | USD |\n|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        tk = r["tokens"]
        print(f"| {r['name']} | {r['seconds']} | {r['tool_calls']} | {r['turns']} | "
              f"{tk['prompt_text']} | {tk['prompt_audio']} | {tk['output_text']} | "
              f"{tk['output_audio']} | {tk['thoughts']} | {token_cost_usd(tk, prices):.4f} |")
    core = [r for r in rows if not r["name"].startswith("cleanup")]
    total = sum_tokens(core)
    print(f"\nTransaction (all beats except cleanup): {total}, "
          f"{token_cost_usd(total, prices):.4f} USD, {sum(r['tool_calls'] for r in core)} tool "
          f"calls, {sum(r['turns'] for r in core)} model turns")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
