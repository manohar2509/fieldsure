"""Server-written localized read-back; money and quantity formatting use integers."""

from services.core.domain import split
from services.core.domain.contracts import DraftBody, DraftLine
from services.core.domain.results import PartInfo


def quantity(qty: int, unit: str, language: str | None = None) -> str:
    if unit == "hr":
        if language == "hi-en":
            return f"{qty} ghante" if qty != 1 else "1 ghanta"
        if language == "te-en":
            return f"{qty} gantalu" if qty != 1 else "1 ganta"
        return f"{qty} hours" if qty != 1 else "1 hour"
    if unit == "visit":
        return f"{qty} visits" if qty != 1 else "1 visit"
    if unit != "g":
        return str(qty)
    if qty < 1000:
        return f"{qty} g"
    whole, remainder = divmod(qty, 1000)
    value = f"{whole}.{remainder:03d}".rstrip("0").rstrip(".")
    return f"{value} kg"


def money(paise: int, grouped: bool = True) -> str:
    whole, fraction = divmod(paise, 100)
    digits = str(whole)
    if grouped and len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        chunks: list[str] = []
        while head:
            chunks.insert(0, head[-2:])
            head = head[:-2]
        digits = ",".join([*chunks, tail])
    return digits + (f".{fraction:02d}" if fraction else "")


def _part_sentences(
    lines: list[DraftLine],
    parts: dict[str, PartInfo],
    warehouses: dict[str, str],
    aliases: list[tuple[str, str]],
    language: str | None,
    procured: dict[str, str] | None,
    to_order: dict[str, str] | None,
    prefix: str = "",
) -> tuple[list[str], list[str]]:
    """One sentence per part. A part that comes from more than one source says how many come
    from each, in plain words (S1d). Returns the sentences and the words that must be heard."""
    alias_parts: dict[str, set[str]] = {}
    for alias, part_id in aliases:
        alias_parts.setdefault(alias.lower(), set()).add(part_id)
    groups: dict[str, list[DraftLine]] = {}
    for line in lines:
        groups.setdefault(line.part_id, []).append(line)
    sentences: list[str] = []
    critical: list[str] = []

    def heard(part: PartInfo, n: int) -> str:
        text = quantity(n, part.unit, language)
        if part.unit in ("hr", "visit"):
            return f"{text}|{n}"
        return f"{text}|{n} g" if part.unit == "g" and n >= 1000 else text

    for part_id, group in groups.items():
        part = parts[part_id]
        charge = "covered" if not group[0].billable else "charged"
        if group[0].line_kind == "labour":
            line = group[0]
            sentences.append(
                f"{prefix}{quantity(line.qty, part.unit, language)} {part.name}, {charge}"
            )
        elif len(group) == 1:
            line = group[0]
            sentences.append(
                f"{prefix}{quantity(line.qty, part.unit)} {part.name}, {charge}, "
                + (procured or {}).get(
                    f"{line.part_id}@{line.warehouse_id}",
                    f"from {warehouses[line.warehouse_id or '']}")
            )
        else:
            phrases = [
                split.portion_phrase(
                    quantity(ln.qty, part.unit), warehouses[ln.warehouse_id or ""],
                    (to_order or {}).get(f"{ln.part_id}@{ln.warehouse_id}"), language)
                for ln in group
            ]
            total = quantity(sum(ln.qty for ln in group), part.unit)
            sentences.append(prefix + split.split_sentence(total, part.name, charge, phrases))
            critical.append(heard(part, sum(ln.qty for ln in group)))
        names = [
            part.name.lower(),
            *sorted(alias for alias, ids in alias_parts.items() if ids == {part.part_id}),
        ]
        critical.append("|".join(dict.fromkeys(names)))
        critical.extend(heard(part, ln.qty) for ln in group)
    return sentences, critical


def build(
    body: DraftBody,
    parts: dict[str, PartInfo],
    warehouses: dict[str, str],
    aliases: list[tuple[str, str]],
    language: str | None,
    procured: dict[str, str] | None = None,
    to_order: dict[str, str] | None = None,
) -> tuple[str, list[str]]:
    """`procured` maps "part_id@warehouse_id" of a procurement line to its spoken source, for
    example "ordered, about 2 to 3 days". Such a line says that instead of "from <warehouse>"
    (CR37). `to_order` is the same for a portion of a split part: "to be ordered, about 2 to 3
    days" (S1d)."""
    if body.kind == "cancel" and body.cancellation is not None:
        return _build_cancellation(body, parts, warehouses, aliases, language)
    if body.kind == "complete":
        return _build_completion(body, parts, warehouses, aliases, language)
    if body.kind == "credit_note":
        return _build_credit_note(body, language)
    templates = {
        "en": (
            "Final: authorise repair",
            "authorise|authorize",
            "Customer charge",
            "No customer charge",
            'The repair is not complete yet. Say "haan confirm" to confirm.',
        ),
        "hi-en": (
            "Final: repair ki manzoori",
            "repair ki manzoori",
            "Customer ka charge",
            "Customer ka charge nahi hai",
            'Repair abhi poora nahi hua hai. Confirm karne ke liye "haan confirm" boliye.',
        ),
        "te-en": (
            "Final: repair anumathi",
            "repair anumathi",
            "Customer charge",
            "Customer charge ledu",
            'Repair inka poorthi kaaledu. Confirm cheyadaniki "avunu confirm" cheppandi.',
        ),
    }
    opening, operation, charge, free, ending = templates.get(language or "", templates["en"])
    lines, spoken = _part_sentences(
        body.lines, parts, warehouses, aliases, language, procured, to_order)
    critical = [operation, *spoken]
    total = sum(line.amount_paise for line in body.lines)
    if total:
        critical.append(money(total, grouped=False))
    text = ". ".join([opening, *lines, f"{charge} ₹{money(total)}" if total else free, ending])
    return text, list(dict.fromkeys(critical))


def _build_cancellation(
    body: DraftBody,
    parts: dict[str, PartInfo],
    warehouses: dict[str, str],
    aliases: list[tuple[str, str]],
    language: str | None,
) -> tuple[str, list[str]]:
    assert body.cancellation is not None
    templates = {
        "en": (
            "Final: cancel unused lines",
            "cancel",
            "Released value",
            "No released charge",
            "Remaining estimate",
            "No remaining customer charge",
            'Confirm only to cancel these unused parts. Say "haan confirm" to confirm.',
        ),
        "hi-en": (
            "Final: unused parts cancel karna hai",
            "cancel",
            "Kam hua charge",
            "Koi charge kam nahi hua",
            "Bacha hua estimate",
            "Customer ka charge ab nahi hai",
            'Yeh sirf unused parts cancel karne ke liye hai. '
            'Confirm karne ke liye "haan confirm" boliye.',
        ),
        "te-en": (
            "Final: unused parts cancel cheyali",
            "cancel",
            "Thaggina charge",
            "Charge thaggaledu",
            "Migilina estimate",
            "Customer charge ledu",
            'Idi kevalam unused parts cancel cheyadaniki matrame. '
            'Confirm cheyadaniki "avunu confirm" cheppandi.',
        ),
    }
    opening, operation, released_label, no_released, remaining_label, no_remaining, ending = (
        templates.get(language or "", templates["en"])
    )
    critical = [operation]
    lines = []
    alias_parts: dict[str, set[str]] = {}
    for alias, part_id in aliases:
        alias_parts.setdefault(alias.lower(), set()).add(part_id)
    for line in body.lines:
        part = parts[line.part_id]
        qty = quantity(line.qty, part.unit)
        lines.append(
            f"Cancel {qty} {part.name}, {'covered' if not line.billable else 'charged'}, "
            f"from {warehouses[line.warehouse_id or '']}"
        )
        names = [
            part.name.lower(),
            *sorted(alias for alias, ids in alias_parts.items() if ids == {part.part_id}),
        ]
        critical.extend(
            [
                "|".join(dict.fromkeys(names)),
                f"{qty}|{line.qty} g" if part.unit == "g" and line.qty >= 1000 else qty,
            ]
        )
    released = sum(line.amount_paise for line in body.lines)
    remaining = body.cancellation.remaining_total_paise
    if released:
        critical.append(money(released, grouped=False))
    if remaining:
        critical.append(money(remaining, grouped=False))
    released_text = f"{released_label} ₹{money(released)}" if released else no_released
    remaining_text = f"{remaining_label} ₹{money(remaining)}" if remaining else no_remaining
    text = ". ".join([opening, *lines, released_text, remaining_text, ending])
    return text, list(dict.fromkeys(critical))


def _build_completion(
    body: DraftBody,
    parts: dict[str, PartInfo],
    warehouses: dict[str, str],
    aliases: list[tuple[str, str]],
    language: str | None,
) -> tuple[str, list[str]]:
    templates = {
        "en": (
            "Final: complete repair",
            "complete",
            "Final invoice total",
            "No customer charge",
            'Say "haan confirm" to complete the job.',
        ),
        "hi-en": (
            "Final: repair complete karna hai",
            "complete",
            "Final bill",
            "Customer ka charge nahi hai",
            'Job complete karne ke liye "haan confirm" boliye.',
        ),
        "te-en": (
            "Final: repair poorthi cheyali",
            "complete",
            "Final bill",
            "Customer charge ledu",
            'Job poorthi cheyadaniki "avunu confirm" cheppandi.',
        ),
    }
    opening, operation, charge, free, ending = templates.get(language or "", templates["en"])
    lines, spoken = _part_sentences(
        body.lines, parts, warehouses, aliases, language, None, None, prefix="Used ")
    critical = [operation, *spoken]
    total = sum(line.amount_paise for line in body.lines)
    if total:
        critical.append(money(total, grouped=False))
    text = ". ".join([opening, *lines, f"{charge} ₹{money(total)}" if total else free, ending])
    return text, list(dict.fromkeys(critical))


def _build_credit_note(body: DraftBody, language: str | None) -> tuple[str, list[str]]:
    import json

    meta = json.loads(body.notes or "{}") if body.notes.startswith("{") else {}
    amount = int(meta.get("amount_paise", 0))
    reason = str(meta.get("reason", body.notes or "adjustment"))
    templates = {
        "en": (
            f"Final: credit note of ₹{money(amount)} for {reason}",
            "credit note",
            'Say "haan confirm" to issue credit note.',
        ),
        "hi-en": (
            f"Final: ₹{money(amount)} ka credit note, wajah {reason}",
            "credit note",
            'Credit note ke liye "haan confirm" boliye.',
        ),
        "te-en": (
            f"Final: ₹{money(amount)} credit note, kaaranam {reason}",
            "credit note",
            'Credit note kosam "avunu confirm" cheppandi.',
        ),
    }
    opening, operation, ending = templates.get(language or "", templates["en"])
    critical = [operation, money(amount, grouped=False)]
    return f"{opening}. {ending}", critical
