"""Validate the immutable snapshot before making any external write."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator


class SnapshotLine(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    line_no: StrictInt = Field(gt=0)
    part_id: str
    unit: Literal["g", "pc", "hr", "visit"]
    qty: StrictInt = Field(gt=0)
    warehouse_id: str | None = None
    line_kind: Literal["part", "labour"] = "part"
    source_kind: Literal["van", "depot", "procurement", "service"]
    reserve: StrictBool
    coverage: str
    billable: StrictBool
    rate_paise: StrictInt = Field(ge=0)
    amount_paise: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def check_line(self):
        if self.amount_paise != (self.qty * self.rate_paise if self.billable else 0):
            raise ValueError("line amount differs from its integer price")
        if self.line_kind == "labour":
            if self.reserve:
                raise ValueError("labour line cannot be reserved")
        elif self.reserve != (self.source_kind != "procurement"):
            raise ValueError("reservation flag differs from source")
        return self


class WorkOrder(BaseModel):
    id: str
    client_id: str
    serial_no: str
    contract_id: str | None
    assigned_to: str


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    schema_version: Literal[1] = Field(alias="schema")
    event_id: str
    operation_id: str
    receipt_id: str
    kind: Literal["authorise"]
    seq: StrictInt = Field(gt=0)
    committed_at: str
    work_order: WorkOrder
    lines: list[SnapshotLine] = Field(min_length=1)
    total_paise: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def check_total(self):
        datetime.fromisoformat(self.committed_at)
        if sum(line.amount_paise for line in self.lines) != self.total_paise:
            raise ValueError("snapshot total differs from line amounts")
        if len({line.line_no for line in self.lines}) != len(self.lines):
            raise ValueError("duplicate line number")
        return self


class CancelRelease(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    reservation_id: str = Field(min_length=1)
    original_line_no: StrictInt = Field(gt=0)
    original_reservation_event_id: str = Field(min_length=1)
    part_id: str
    unit: Literal["g", "pc"]
    warehouse_id: str
    source_kind: Literal["van", "depot", "procurement"]
    reserve: StrictBool
    qty: StrictInt = Field(gt=0)
    expected_qty: StrictInt = Field(gt=0)
    remaining_qty: StrictInt = Field(ge=0)
    issued_qty: StrictInt = Field(ge=0)
    rate_paise: StrictInt = Field(ge=0)
    billable: StrictBool
    amount_paise: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def check_release(self):
        if self.expected_qty - self.remaining_qty != self.qty:
            raise ValueError("release qty differs from expected minus remaining")
        if self.amount_paise != (self.qty * self.rate_paise if self.billable else 0):
            raise ValueError("release amount differs from its integer price")
        if self.reserve != (self.source_kind != "procurement"):
            raise ValueError("reservation flag differs from source")
        return self


class CancelStateLine(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    original_line_no: StrictInt = Field(gt=0)
    reservation_id: str = Field(min_length=1)
    part_id: str
    unit: Literal["g", "pc"]
    warehouse_id: str
    source_kind: Literal["van", "depot", "procurement"]
    reserve: StrictBool
    qty: StrictInt = Field(gt=0)
    remaining_qty: StrictInt = Field(ge=0)
    issued_qty: StrictInt = Field(ge=0)
    rate_paise: StrictInt = Field(ge=0)
    billable: StrictBool
    amount_paise: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def check_state_line(self):
        if self.qty != self.remaining_qty + self.issued_qty:
            raise ValueError("line qty differs from remaining plus issued")
        if self.amount_paise != (self.qty * self.rate_paise if self.billable else 0):
            raise ValueError("line amount differs from its integer price")
        return self


class CancelSnapshot(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    schema_version: Literal[2] = Field(alias="schema")
    event_id: str
    operation_id: str
    receipt_id: str
    original_operation_id: str
    original_event_id: str
    prior_cancellation_event_id: str | None = None
    kind: Literal["cancel"]
    seq: StrictInt = Field(gt=0)
    committed_at: str
    work_order: WorkOrder
    reason: Literal["CUSTOMER_DECLINED"]
    releases: list[CancelRelease] = Field(min_length=1)
    before_lines: list[CancelStateLine] = Field(min_length=1)
    remaining_lines: list[CancelStateLine]
    released_paise: StrictInt = Field(ge=0)
    remaining_total_paise: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def check_totals(self):
        datetime.fromisoformat(self.committed_at)
        if sum(rel.amount_paise for rel in self.releases) != self.released_paise:
            raise ValueError("released_paise differs from release amounts")
        if sum(line.amount_paise for line in self.remaining_lines) != self.remaining_total_paise:
            raise ValueError("remaining_total_paise differs from remaining line amounts")
        if len({rel.original_line_no for rel in self.releases}) != len(self.releases):
            raise ValueError("duplicate original_line_no in releases")
        before_by_line = {line.original_line_no: line for line in self.before_lines}
        after_by_line = {line.original_line_no: line for line in self.remaining_lines}
        for rel in self.releases:
            before = before_by_line.get(rel.original_line_no)
            if before is None or before.remaining_qty != rel.expected_qty:
                raise ValueError("release expected_qty differs from before_lines")
            after_qty = (
                after_by_line[rel.original_line_no].qty
                if rel.original_line_no in after_by_line
                else 0
            )
            if before.qty - after_qty != rel.qty:
                raise ValueError("financial delta differs from release qty")
        return self


class InvoiceTermsSnapshot(BaseModel):
    """Mode, tax and client tax details fixed at commit time (CR41). Absent on older rows, which
    behave as before: auto-submit, no tax line."""

    model_config = ConfigDict(extra="forbid", strict=True)
    mode: Literal["auto", "finance_review"]
    subtotal_paise: StrictInt = Field(ge=0)
    tax_rate_bp: StrictInt = Field(ge=0, le=2800)
    tax_paise: StrictInt = Field(ge=0)
    total_paise: StrictInt = Field(ge=0)
    gstin: str | None = None
    place_of_supply: str | None = None

    @model_validator(mode="after")
    def check_money(self):
        if self.tax_paise != (self.subtotal_paise * self.tax_rate_bp + 5000) // 10000:
            raise ValueError("tax differs from the rounding rule")
        if self.total_paise != self.subtotal_paise + self.tax_paise:
            raise ValueError("invoice total differs from subtotal plus tax")
        return self


class CompleteSnapshot(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    schema_version: Literal[1] = Field(alias="schema")
    event_id: str
    operation_id: str
    receipt_id: str
    authorised_operation_id: str
    kind: Literal["complete"]
    seq: StrictInt = Field(gt=0)
    committed_at: str
    work_order: WorkOrder
    lines: list[SnapshotLine] = Field(min_length=1)
    total_paise: StrictInt = Field(ge=0)
    invoice: InvoiceTermsSnapshot | None = None

    @model_validator(mode="after")
    def check_total(self):
        datetime.fromisoformat(self.committed_at)
        if sum(line.amount_paise for line in self.lines) != self.total_paise:
            raise ValueError("completion snapshot total differs from line amounts")
        if self.invoice is not None and self.invoice.subtotal_paise != self.total_paise:
            raise ValueError("invoice subtotal differs from the completion total")
        if len({line.line_no for line in self.lines}) != len(self.lines):
            raise ValueError("duplicate line number")
        return self


class CreditNoteSnapshot(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    schema_version: Literal[1] = Field(alias="schema")
    event_id: str
    operation_id: str
    receipt_id: str
    completion_operation_id: str
    completion_event_id: str
    kind: Literal["credit_note"]
    seq: StrictInt = Field(gt=0)
    committed_at: str
    work_order: WorkOrder
    amount_paise: StrictInt = Field(gt=0)
    reason: str = Field(min_length=1)
    total_paise: StrictInt = Field(gt=0)

    @model_validator(mode="after")
    def check_total(self):
        datetime.fromisoformat(self.committed_at)
        if self.amount_paise != self.total_paise:
            raise ValueError("credit note amount differs from total")
        return self


class PickupLine(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    original_line_no: StrictInt = Field(gt=0)
    part_id: str
    unit: Literal["g", "pc"]
    qty: StrictInt = Field(gt=0)
    from_warehouse_id: str = Field(min_length=1)
    to_warehouse_id: str = Field(min_length=1)
    reservation_event_id: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_line(self):
        if self.from_warehouse_id == self.to_warehouse_id:
            raise ValueError("pick-up needs two different warehouses")
        return self


class PickupSnapshot(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    schema_version: Literal[1] = Field(alias="schema")
    event_id: str
    operation_id: str
    receipt_id: str
    original_event_id: str
    kind: Literal["pickup"]
    seq: StrictInt = Field(gt=0)
    committed_at: str
    work_order: WorkOrder
    lines: list[PickupLine] = Field(min_length=1)

    @model_validator(mode="after")
    def check_lines(self):
        datetime.fromisoformat(self.committed_at)
        if len({line.original_line_no for line in self.lines}) != len(self.lines):
            raise ValueError("duplicate line number")
        return self


class ProcurementLine(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    line_no: StrictInt = Field(gt=0)
    part_id: str
    unit: Literal["g", "pc"]
    qty: StrictInt = Field(gt=0)
    lead_days_min: StrictInt = Field(ge=0)
    lead_days_max: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def check_range(self):
        if self.lead_days_max < self.lead_days_min:
            raise ValueError("lead time range is upside down")
        return self


class ProcurementSnapshot(BaseModel):
    """Ask purchasing for the parts a technician cannot take from a van or depot (CR37)."""

    model_config = ConfigDict(extra="allow", strict=True)
    schema_version: Literal[1] = Field(alias="schema")
    event_id: str
    operation_id: str
    receipt_id: str
    original_event_id: str
    kind: Literal["procurement"]
    seq: StrictInt = Field(gt=1)
    committed_at: str
    work_order: WorkOrder
    lines: list[ProcurementLine] = Field(min_length=1)

    @model_validator(mode="after")
    def check_lines(self):
        datetime.fromisoformat(self.committed_at)
        if len({line.line_no for line in self.lines}) != len(self.lines):
            raise ValueError("duplicate line number")
        return self


class InvoiceSubmitSnapshot(BaseModel):
    """Finance review is done: submit the draft Sales Invoice of the completion (CR41)."""

    model_config = ConfigDict(extra="allow", strict=True)
    schema_version: Literal[1] = Field(alias="schema")
    event_id: str
    operation_id: str
    receipt_id: str
    completion_event_id: str
    kind: Literal["invoice_submit"]
    seq: StrictInt = Field(gt=1)
    committed_at: str
    work_order: WorkOrder
    reviewed_by: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_time(self):
        datetime.fromisoformat(self.committed_at)
        return self


def parse_snapshot(
    payload: dict,
) -> (Snapshot | CancelSnapshot | CompleteSnapshot | CreditNoteSnapshot | PickupSnapshot
      | ProcurementSnapshot | InvoiceSubmitSnapshot):
    if payload.get("kind") == "invoice_submit":
        return InvoiceSubmitSnapshot.model_validate(payload)
    if payload.get("kind") == "procurement":
        return ProcurementSnapshot.model_validate(payload)
    if payload.get("kind") == "pickup":
        return PickupSnapshot.model_validate(payload)
    if payload.get("kind") == "cancel" or payload.get("schema") == 2:
        return CancelSnapshot.model_validate(payload)
    if payload.get("kind") == "complete":
        return CompleteSnapshot.model_validate(payload)
    if payload.get("kind") == "credit_note":
        return CreditNoteSnapshot.model_validate(payload)
    return Snapshot.model_validate(payload)
