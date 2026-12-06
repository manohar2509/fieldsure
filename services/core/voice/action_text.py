"""What a tool call says in plain words, for the action timeline. Part names come from the
parts table, quantities are shown with their unit. Never the raw arguments."""
from __future__ import annotations

from typing import Any

from services.core.domain.results import PartInfo


def _qty(qty: Any, unit: str) -> str:
    if not isinstance(qty, int) or isinstance(qty, bool):
        return "some"
    if unit == "g" and qty >= 1000 and qty % 100 == 0:
        return f"{qty / 1000:g} kg"
    return f"{qty} {unit}"


def _line(part_id: str, qty: Any, parts: dict[str, PartInfo]) -> str:
    part = parts.get(part_id)
    if part is None:
        return "an unknown part"
    return f"{_qty(qty, part.unit)} {part.name}"


def describe_call(name: str, args: dict[str, Any], parts: dict[str, PartInfo]) -> str:
    match name:
        case "get_job_context":
            return "Asked for the job details"
        case "resolve_part":
            return f"Asked which part \"{str(args.get('spoken_name', ''))[:60]}\" is"
        case "apply_draft_patch":
            bits: list[str] = []
            for line in args.get("add") or []:
                data = line if isinstance(line, dict) else line.model_dump()
                bits.append("add " + _line(str(data.get("part_id")), data.get("qty"), parts))
            for part_id in args.get("remove_part_ids") or []:
                bits.append("remove " + (parts[part_id].name if part_id in parts else "a part"))
            for part_id, qty in (args.get("set_qty") or {}).items():
                bits.append("set " + _line(str(part_id), qty, parts))
            if args.get("notes"):
                bits.append("add a note")
            return "Asked to change the order: " + (", ".join(bits) or "no change")
        case "validate_draft":
            return "Asked the server to check coverage, stock, repeat repairs and limits"
        case "choose_option":
            return "Chose a stock source"
        case "request_approval":
            return "Asked for the manager's approval"
        case "prepare_confirmation":
            return "Asked the server for the read-back"
        case "propose_cancellation":
            return "Proposed cancelling parts"
        case "propose_completion":
            return "Proposed marking the repair complete"
        case "propose_credit_note":
            return "Proposed a credit note"
        case "confirm_pickup":
            return "Said the depot parts are collected"
        case "get_operation_status":
            return "Asked whether the save went through"
        case _:
            return f"Called {name}"
