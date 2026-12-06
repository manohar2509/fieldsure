"""Pure R02-R09 evaluation over a server-owned snapshot."""

from dataclasses import dataclass, field

from services.core.domain.contracts import DraftBody, ErrorCode, Finding, RuleId

REVIEW_WINDOW_DAYS = 90


@dataclass(frozen=True)
class Snapshot:
    limits: dict[str, tuple[int, int]]
    fitted: set[str]
    stock: dict[tuple[str, str], int]
    sources: dict[str, str]
    tech_cap_paise: int
    client_cap_paise: int
    committed_paise: int = 0
    history: dict[str, list[tuple[str, int]]] = field(default_factory=dict)
    # R12 (CR37): cost to FieldSure per base unit, and the owner-set limit for one draft.
    part_cost_paise: dict[str, int] = field(default_factory=dict)
    procurement_limit_paise: int = 0
    # S3 (CR42): active service/labour limits (service_id -> (min_qty, max_qty)).
    labour_limits: dict[str, tuple[int, int]] = field(default_factory=dict)


def evaluate(body: DraftBody, snapshot: Snapshot) -> list[Finding]:
    findings = []

    def add(rule, severity, code, message, options=None):
        findings.append(
            Finding(rule=rule, severity=severity, code=code, message=message, options=options or [])
        )

    if not body.lines:
        add(RuleId.R03, "block", ErrorCode.QTY_OUT_OF_RANGE, "Add at least one part")
    totals: dict[str, int] = {}
    for line in body.lines:
        totals[line.part_id] = totals.get(line.part_id, 0) + line.qty
    said: set[str] = set()  # rules about the part itself are said once, even when it is split
    for line in body.lines:
        part = line.part_id
        if line.line_kind == "labour":
            if part not in snapshot.labour_limits:
                if part not in said:
                    add(RuleId.R02, "block", ErrorCode.UNKNOWN_PART,
                        f"{part} is not an active labour service")
                    said.add(part)
                continue
            if part not in said:
                said.add(part)
                minimum, maximum = snapshot.labour_limits[part]
                if not minimum <= totals[part] <= maximum:
                    add(
                        RuleId.R03,
                        "block",
                        ErrorCode.QTY_OUT_OF_RANGE,
                        f"{part}: quantity must be {minimum} to {maximum}",
                    )
                if line.coverage == "unknown":
                    add(RuleId.R05, "warn", ErrorCode.NOT_COVERED,
                        f"{part}: coverage needs manager review")
                else:
                    add(RuleId.R04, "info", None, f"{part}: {line.coverage}")
            continue
        if part not in snapshot.fitted or part not in snapshot.limits:
            if part not in said:
                add(RuleId.R02, "block", ErrorCode.UNKNOWN_PART,
                    f"{part} is not fitted to this asset")
                said.add(part)
            continue
        if part not in said:
            said.add(part)
            minimum, maximum = snapshot.limits[part]
            if not minimum <= totals[part] <= maximum:
                add(
                    RuleId.R03,
                    "block",
                    ErrorCode.QTY_OUT_OF_RANGE,
                    f"{part}: quantity must be {minimum} to {maximum}",
                )
            if line.coverage == "unknown":
                add(RuleId.R05, "warn", ErrorCode.NOT_COVERED,
                    f"{part}: coverage needs manager review")
            else:
                add(RuleId.R04, "info", None, f"{part}: {line.coverage}")
            for work_order, days in snapshot.history.get(part, []):
                add(
                    RuleId.R06,
                    "warn",
                    ErrorCode.REPEAT_REPAIR,
                    f"{part} was replaced on {work_order}, {days} days ago",
                )
        options = [
            f"{part}@{warehouse}"
            for warehouse, kind in sorted(snapshot.sources.items())
            if kind == "procurement" or snapshot.stock.get((warehouse, part), 0) >= line.qty
        ]
        if line.warehouse_id is None or f"{part}@{line.warehouse_id}" not in options:
            add(
                RuleId.R07,
                "block",
                ErrorCode.INSUFFICIENT_STOCK,
                f"Choose an available source for {part}",
                options,
            )
        elif len(options) > 1 and sum(1 for ln in body.lines if ln.part_id == part) == 1:
            add(RuleId.R07, "info", None, f"Other sources for {part}", options)
    procured = sum(
        line.qty * snapshot.part_cost_paise.get(line.part_id, 0)
        for line in body.lines
        if snapshot.sources.get(line.warehouse_id or "") == "procurement"
    )
    if procured > snapshot.procurement_limit_paise:
        add(
            RuleId.R12,
            "warn",
            ErrorCode.APPROVAL_REQUIRED,
            "Parts to order cost the company more than the limit for one job",
        )
    elif procured:
        add(RuleId.R12, "info", None, "Parts to order are shown to the manager for information")
    total = snapshot.committed_paise + sum(line.amount_paise for line in body.lines)
    if total > snapshot.tech_cap_paise:
        add(
            RuleId.R08,
            "warn",
            ErrorCode.TECH_CAP_EXCEEDED,
            "Visit charge exceeds technician authority",
        )
    if total > snapshot.client_cap_paise:
        add(
            RuleId.R09,
            "block",
            ErrorCode.CLIENT_CAP_EXCEEDED,
            "Visit charge exceeds client preapproval",
        )
    return findings
