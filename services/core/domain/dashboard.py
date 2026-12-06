"""Reply shapes of `GET /v1/dashboard` (change request 26). Plain data: no database.

Money is integer paise. Ages and durations are whole seconds. A figure that cannot be computed
is `None`, never 0. Every list is capped at `LIST_LIMIT` rows.
"""
from __future__ import annotations

from typing import Literal

from services.core.domain.contracts import Model, Paise
from services.core.domain.vocab import Role

LIST_LIMIT = 20


class AgeBands(Model):
    under_5_min: int
    from_5_to_15_min: int
    over_15_min: int


class Waiting(Model):
    count: int
    oldest_seconds: int | None
    bands: AgeBands


class ManagerWaiting(Waiting):
    value_paise: Paise


class Decided24h(Model):
    approved: int
    rejected: int


TechnicianState = Literal["waiting_on_manager", "on_call", "idle"]


class TeamMember(Model):
    id: str
    name: str
    employee_code: str | None
    territory: str | None
    manager_id: str | None
    state: TechnicianState
    voice_open: bool
    open_jobs: int
    waiting_count: int
    waiting_paise: Paise | None  # null for Ops: the money of one request is the manager's
    last_activity_at: str | None


class RepeatRepair(Model):
    serial_no: str
    part_id: str
    part_name: str
    client_name: str
    times: int
    first_at: str
    last_at: str
    days_since_last: int
    last_work_order_id: str


class DecisionRow(Model):
    draft_id: str
    work_order_id: str
    client_name: str
    technician_id: str
    technician_name: str
    decision: Literal["approved", "rejected"]
    note: str
    superseded: bool
    decided_at: str
    wait_seconds: int | None
    total_paise: Paise


class ManagerDashboard(Model):
    waiting: ManagerWaiting
    decided_24h: Decided24h
    median_decide_seconds_7d: int | None
    decisions_7d: int
    authorised_7d_paise: Paise
    limit_paise: Paise | None
    team: list[TeamMember]
    repeats: list[RepeatRepair]
    history: list[DecisionRow]


class JobsByState(Model):
    open_pool: int
    open: int
    drafting: int
    waiting_on_manager: int
    waiting_for_confirmation: int
    authorised: int
    completion_review: int
    completed: int
    cancelled: int
    total: int


class FailedSync(Model):
    work_order_id: str
    kind: str
    attempts: int
    last_error: str | None
    created_at: str


class ErpSync(Model):
    pending: int
    failed: int
    synced: int
    oldest_pending_seconds: int | None
    last_synced_at: str | None
    failures: list[FailedSync]


class ReplyLatency(Model):
    samples: int
    p50_ms: int | None
    p90_ms: int | None


class VoiceHealth(Model):
    open_sessions: int
    sessions_24h: int
    reconnects_24h: int
    reply_latency_24h: ReplyLatency


class OpenPool(Model):
    count: int
    oldest_seconds: int | None


class StockRisk(Model):
    warehouse_id: str
    warehouse_name: str
    part_id: str
    part_name: str
    unit: Literal["g", "pc"]
    on_hand: int
    reserved: int
    available: int
    max_qty: int
    status: Literal["out", "low"]


class Cancellations(Model):
    count: int
    released_paise: Paise
    credit_notes: int
    credit_note_paise: Paise


class ClientValue(Model):
    client_id: str
    client_name: str
    jobs: int
    authorised_paise: Paise
    visit_cap_paise: Paise


class TeamHealth(Model):
    active: int
    invited: int
    disabled: int
    never_signed_in: int
    signed_in_7d: int
    last_sign_in_at: str | None


class OpsDashboard(Model):
    jobs_by_state: JobsByState
    waiting_on_manager: Waiting
    erp: ErpSync
    erp_failed: int
    erp_stuck: int
    voice: VoiceHealth
    pool: OpenPool
    technicians: list[TeamMember]
    stock_risk: list[StockRisk]
    repeats: list[RepeatRepair]
    cancellations_7d: Cancellations
    value_by_client_30d: list[ClientValue]
    team_health: TeamHealth


class Dashboard(Model):
    generated_at: str
    role: Role
    manager: ManagerDashboard | None = None
    ops: OpsDashboard | None = None
