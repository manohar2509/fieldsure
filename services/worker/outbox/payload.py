"""Validate the immutable snapshot before making any external write."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator


class SnapshotLine(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    line_no: StrictInt = Field(gt=0)
    part_id: str
    unit: Literal["g", "pc"]
    qty: StrictInt = Field(gt=0)
    warehouse_id: str
    source_kind: Literal["van", "depot", "procurement"]
    reserve: StrictBool
    coverage: str
    billable: StrictBool
    rate_paise: StrictInt = Field(ge=0)
    amount_paise: StrictInt = Field(ge=0)

    @model_validator(mode="after")
    def check_line(self):
        if self.amount_paise != (self.qty * self.rate_paise if self.billable else 0):
            raise ValueError("line amount differs from its integer price")
        if self.reserve != (self.source_kind != "procurement"):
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
