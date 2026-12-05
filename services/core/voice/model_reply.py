"""What the model is shown of a tool reply.

The tool functions return the full reply (the screen, the timeline and the tests read it).
Live bills every token of the context again on each model turn, so the model gets a smaller copy:
only the ids it passes back, the facts it may speak, the version and the legal next tools. Never
sent: money (the server prices and only the read-back says amounts), hashes, draft ids (the server
injects the draft), null and empty fields, and what a reply already said earlier in the session.
`say_aloud`, `readback_text`, `version`, `phase` and every error field are copied unchanged.
"""
from __future__ import annotations

from typing import Any

_ALWAYS_DROP = frozenset({
    "canonical_hash", "draft_id", "total_paise", "remaining_total_paise", "estimate_paise",
    "tech_cap_paise", "client_preapproval_cap_paise", "client_id", "contract_id",
    "work_order_id", "reasons", "cancellation",
})
_LINE_KEYS = ("part_id", "qty", "warehouse_id", "coverage")


def _lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: ln[k] for k in _LINE_KEYS if ln.get(k) is not None} for ln in lines]


def _findings(findings: list[dict[str, Any]], said: bool) -> list[dict[str, Any]]:
    """Coverage per line is already on the patch reply, so the "covered" and "excluded" notes
    (rule R04) are not repeated. R06 and R08 are dropped when `say_aloud` already states them.
    A finding keeps its severity, its words and its stock options."""
    out = []
    for f in findings:
        if f.get("rule") == "R04" and f.get("severity") == "info":
            continue
        if said and f.get("rule") in ("R06", "R08"):
            continue
        item: dict[str, Any] = {"severity": f["severity"], "message": f["message"]}
        if f.get("options"):
            item["options"] = f["options"]
        out.append(item)
    return out


def _stock(rows: list[dict[str, Any]]) -> list[str]:
    """One short string per part: "PT-01 Pressure transducer (pc): DEPOT-MADHAPUR 1, V-17 0"."""
    by_part: dict[str, dict[str, Any]] = {}
    for r in rows:
        entry = by_part.setdefault(r["part_id"], {"name": r.get("name", ""), "unit": r.get(
            "unit", ""), "at": []})
        entry["at"].append(f"{r['warehouse_id']} {r['available']}")
    return [f"{pid} {e['name']} ({e['unit']}): {', '.join(e['at'])}" for pid, e in by_part.items()]


def _coverage(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    return {"covered": [r["part_id"] for r in rows if r.get("covered")],
            "not_covered": [r["part_id"] for r in rows if not r.get("covered")]}


def _candidates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: c[k] for k in ("part_id", "name", "unit") if k in c} for c in rows]


def compact(reply: dict[str, Any], last_allowed: list[str] | None) -> dict[str, Any]:
    """The model-facing copy of one tool reply. `last_allowed` is the allowed_tools list the
    model was last shown in this Live session (None at the start of a session)."""
    out: dict[str, Any] = {}
    for key, value in reply.items():
        if key == "fitted_parts":
            out[key] = value  # an empty fitted catalogue is authoritative too
            continue
        if key in _ALWAYS_DROP or value is None or value == [] or value == {} or value == "":
            continue
        if key == "lines":
            out[key] = _lines(value)
        elif key == "findings":
            out[key] = _findings(value, bool(reply.get("say_aloud")))
        elif key == "stock":
            out[key] = _stock(value)
        elif key == "coverage" and isinstance(value, list):
            out[key] = _coverage(value)
        elif key == "candidates":
            out[key] = _candidates(value)
        elif key == "draft" and isinstance(value, dict):
            out[key] = {k: v for k, v in value.items() if k not in _ALWAYS_DROP | {"draft_id"}
                        and v not in (None, [], "")}
        elif (key in ("superseded_approvals", "already_requested") and not value) or (
                key == "changed" and value):
            continue
        else:
            out[key] = value
    allowed = out.get("allowed_tools")
    if reply.get("ok") is not False and allowed and allowed == last_allowed:
        del out["allowed_tools"]  # unchanged since the last reply; the model has it above
    return out


def lean_schema(node: Any, names: bool = False) -> Any:
    """The tool schema the model is shown, without what it never needs: titles, `default: null`
    and the `anyOf null` wrapper of an optional parameter (it is simply not in `required`).
    `names` is True for the dict that maps parameter names to schemas: its keys are kept."""
    if isinstance(node, list):
        return [lean_schema(n) for n in node]
    if not isinstance(node, dict):
        return node
    if names:
        return {k: lean_schema(v) for k, v in node.items()}
    any_of = node.get("anyOf")
    if isinstance(any_of, list) and len(any_of) == 2 and {"type": "null"} in any_of:
        inner = next(n for n in any_of if n != {"type": "null"})
        node = {**{k: v for k, v in node.items() if k != "anyOf"}, **inner}
    return {k: lean_schema(v, names=k in ("properties", "$defs")) for k, v in node.items()
            if k != "title" and not (k == "default" and v is None)}
