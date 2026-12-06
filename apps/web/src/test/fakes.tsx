import { act, render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type {
  Api,
  ApprovalItem,
  Dashboard,
  DispatchWorkOrder,
  DraftView,
  JobContext,
  JobSummary,
  ReceiptView,
} from "../core/api";
import type { CoreEvent, StreamHandlers } from "../core/sse";
import { ServicesProvider, type Services, type VoiceController } from "../services";
import type { VoiceAction } from "../voice/voiceState";

export const job = (over: Partial<JobSummary> = {}): JobSummary => ({
  work_order_id: "WO-4412",
  status: "open",
  client_id: "CL-01",
  client_name: "Aurora Mall",
  serial_no: "VRF-02",
  assigned_to: "T-17",
  draft_id: "D-1",
  draft_version: 2,
  phase: "DRAFTING",
  priority: "normal",
  waiting_for_part: false,
  symptom: "Outdoor unit trips on high pressure",
  site_name: "East Block",
  site_address: "Plot 12, Madhapur",
  contact_name: "Anil Rao",
  contact_phone: "+91 555 010 4412",
  scheduled_from: null,
  scheduled_to: null,
  sla_due_at: "2999-12-05T09:00:00Z",
  ...over,
});

export const draft = (over: Partial<DraftView> = {}): DraftView => ({
  ok: true,
  draft_id: "D-1",
  work_order_id: "WO-4412",
  kind: "authorise",
  status: "open",
  phase: "DRAFTING",
  version: 2,
  canonical_hash: "0123456789abcdef0123",
  lines: [
    {
      part_id: "RF-410A",
      name: "R410A refrigerant gas",
      unit: "g",
      line_kind: "part",
      qty: 3000,
      billable: true,
      coverage: "excluded",
      rate_paise: 320,
      amount_paise: 960000,
    },
  ],
  notes: "",
  total_paise: 960000,
  work_order_version: 1,
  estimate_paise: 0,
  findings: [],
  approvals: [],
  allowed_tools: ["apply_draft_patch"],
  ...over,
});

export const context = (): JobContext => ({
  ok: true,
  work_order_version: 1,
  estimate_paise: 0,
  waiting_for_part: false,
  work_order_id: "WO-4412",
  status: "open",
  client_id: "CL-01",
  client_name: "Aurora Mall",
  serial_no: "VRF-02",
  contract_id: "C7",
  coverage: [{ part_id: "PT-01", covered: true }],
  tech_cap_paise: 500000,
  client_preapproval_cap_paise: 2500000,
  stock: [
    {
      warehouse_id: "V-17",
      warehouse_kind: "van",
      part_id: "RF-410A",
      name: "R410A refrigerant gas",
      unit: "g",
      available: 5000,
    },
  ],
  draft_id: "D-1",
  draft_version: 2,
  phase: "DRAFTING",
  allowed_tools: [],
});

export const approval = (over: Partial<ApprovalItem> = {}): ApprovalItem => ({
  draft_id: "D-1",
  work_order_id: "WO-4412",
  version: 2,
  canonical_hash: "0123456789abcdef0123",
  technician_id: "T-17",
  client_name: "Aurora Mall",
  serial_no: "VRF-02",
  procurement_cost_paise: 0,
  symptom: "Outdoor unit trips on high pressure",
  site_name: "East Block",
  requested_at: "2026-12-03T10:00:00Z",
  reasons: [
    {
      rule: "R08",
      severity: "warn",
      code: "TECH_CAP_EXCEEDED",
      message: "Customer charge exceeds technician limit",
    },
  ],
  lines: draft().lines.map((line) => ({
    ...line,
    qty: 2000,
    amount_paise: 640000,
    warehouse_kind: "van" as const,
  })),
  total_paise: 640000,
  caps: {
    tech_cap_paise: 300000,
    client_cap_paise: 800000,
    committed_paise: 0,
    over_tech_paise: 340000,
    over_client_paise: 0,
  },
  ...over,
});

export const receipt = (over: Partial<ReceiptView> = {}): ReceiptView => ({
  ok: true,
  work_order_id: "WO-4412",
  draft_id: "D-1",
  outcome: "REPAIR_AUTHORISED",
  committed_at: "2026-12-03T10:05:00Z",
  receipt: {
    operation_id: "OP-D-1",
    kind: "authorise",
    version: 2,
    total_paise: 640000,
    lines: draft().lines.map((line) => ({ ...line, qty: 2000, amount_paise: 640000 })),
    erp_status: "PENDING",
  },
  erp: {
    status: "PENDING",
    event_id: "OP-D-1:authorise",
    attempts: 0,
    erp_ref: null,
    last_error: null,
    synced_at: null,
  },
  ...over,
});

const emptyTeamMember = {
  employee_code: null,
  territory: null,
  manager_id: "M-03",
  voice_open: false,
  waiting_count: 0,
  waiting_paise: 0,
  last_activity_at: null,
};

export const managerDashboard = (
  over: Partial<NonNullable<Dashboard["manager"]>> = {},
): Dashboard => ({
  generated_at: "2026-12-05T10:00:00Z",
  role: "manager",
  ops: null,
  manager: {
    waiting: {
      count: 1,
      oldest_seconds: 600,
      bands: { under_5_min: 0, from_5_to_15_min: 1, over_15_min: 0 },
      value_paise: 640000,
    },
    decided_24h: { approved: 2, rejected: 1 },
    median_decide_seconds_7d: 210,
    decisions_7d: 6,
    authorised_7d_paise: 760000,
    limit_paise: 5000000,
    team: [
      {
        ...emptyTeamMember,
        id: "T-17",
        name: "Ravi",
        employee_code: "EMP-17",
        state: "on_call",
        open_jobs: 2,
      },
      { ...emptyTeamMember, id: "T-22", name: "Suresh", state: "idle", open_jobs: 0 },
    ],
    repeats: [
      {
        serial_no: "VRF-02",
        part_id: "PT-01",
        part_name: "Pressure transducer",
        client_name: "Aurora Mall",
        times: 2,
        first_at: "2026-10-01T10:00:00Z",
        last_at: "2026-11-16T10:00:00Z",
        days_since_last: 19,
        last_work_order_id: "WO-4301",
      },
    ],
    history: [
      {
        draft_id: "D-9",
        work_order_id: "WO-4398",
        client_name: "Aurora Mall",
        technician_id: "T-17",
        technician_name: "Ravi",
        decision: "approved",
        note: "Use depot stock",
        superseded: false,
        decided_at: "2026-12-05T09:12:00Z",
        wait_seconds: 180,
        total_paise: 240000,
      },
    ],
    ...over,
  },
});

export const opsDashboard = (over: Partial<NonNullable<Dashboard["ops"]>> = {}): Dashboard => ({
  generated_at: "2026-12-05T10:00:00Z",
  role: "ops",
  manager: null,
  ops: {
    jobs_by_state: {
      open_pool: 3,
      open: 5,
      drafting: 2,
      waiting_on_manager: 4,
      waiting_for_confirmation: 1,
      authorised: 6,
      completion_review: 2,
      completed: 9,
      cancelled: 2,
      total: 34,
    },
    waiting_on_manager: {
      count: 4,
      oldest_seconds: 840,
      bands: { under_5_min: 1, from_5_to_15_min: 3, over_15_min: 0 },
    },
    erp: {
      pending: 2,
      failed: 1,
      synced: 30,
      oldest_pending_seconds: 195,
      last_synced_at: "2026-12-05T09:50:00Z",
      failures: [
        {
          work_order_id: "WO-4526",
          kind: "authorise",
          attempts: 5,
          last_error: "Simulated 503 from the office system",
          created_at: "2026-12-04T10:00:00Z",
        },
      ],
    },
    erp_failed: 1,
    erp_stuck: 0,
    voice: {
      open_sessions: 4,
      sessions_24h: 18,
      reconnects_24h: 5,
      reply_latency_24h: { samples: 66, p50_ms: 1972, p90_ms: 2362 },
    },
    pool: { count: 3, oldest_seconds: 86415 },
    technicians: [
      {
        ...emptyTeamMember,
        id: "T-17",
        name: "Ravi",
        state: "on_call",
        open_jobs: 2,
        waiting_paise: null,
      },
    ],
    stock_risk: [
      {
        warehouse_id: "V-17",
        warehouse_name: "Van 17",
        part_id: "PT-01",
        part_name: "Pressure transducer",
        unit: "pc",
        on_hand: 0,
        reserved: 0,
        available: 0,
        max_qty: 4,
        status: "out",
      },
    ],
    repeats: [
      {
        serial_no: "DC-02",
        part_id: "EV-01",
        part_name: "Expansion valve",
        client_name: "Orion Data Centre",
        times: 3,
        first_at: "2026-09-26T10:00:00Z",
        last_at: "2026-12-01T10:00:00Z",
        days_since_last: 3,
        last_work_order_id: "WO-4525",
      },
    ],
    cancellations_7d: {
      count: 3,
      released_paise: 440000,
      credit_notes: 2,
      credit_note_paise: 440000,
    },
    value_by_client_30d: [
      {
        client_id: "CL-02",
        client_name: "Orion Data Centre",
        jobs: 7,
        authorised_paise: 1110000,
        visit_cap_paise: 2500000,
      },
    ],
    team_health: {
      active: 10,
      invited: 1,
      disabled: 1,
      never_signed_in: 3,
      signed_in_7d: 8,
      last_sign_in_at: "2026-12-05T08:55:00Z",
    },
    ...over,
  },
});

export interface Fakes {
  services: Services;
  api: { [K in keyof Api]: ReturnType<typeof vi.fn> };
  voice: { [K in keyof VoiceController]: ReturnType<typeof vi.fn> };
  emit(event: CoreEvent): void;
  resync(): void;
  voiceDispatch(action: VoiceAction): void;
}

export const dispatchOrder = (over: Partial<DispatchWorkOrder> = {}): DispatchWorkOrder => ({
  work_order_id: "WO-4412",
  client_id: "CL-01",
  client_name: "Aurora Mall",
  serial_no: "VRF-02",
  equipment_model: "VRF outdoor unit",
  assigned_to: "U-RAVI",
  assigned_to_name: "Ravi",
  status: "open",
  tech_cap_paise: 300000,
  version: 1,
  priority: "normal",
  notes: null,
  created_by: "O-01",
  created_at: "2026-12-04T00:00:00Z",
  symptom: "Outdoor unit trips on high pressure",
  site_name: "East Block",
  site_address: "Plot 12, Madhapur",
  contact_name: "Anil Rao",
  contact_phone: "+91 555 010 4412",
  scheduled_from: null,
  scheduled_to: null,
  sla_due_at: "2026-12-05T09:00:00Z",
  details_version: 1,
  ...over,
});

export function fakes(opts: { jobs?: JobSummary[]; draft?: DraftView } = {}): Fakes {
  const api = {
    listApprovals: vi.fn().mockResolvedValue({ ok: true, items: [approval()] }),
    decideApproval: vi.fn().mockResolvedValue({
      ok: true,
      draft_id: "D-1",
      version: 2,
      canonical_hash: "0123456789abcdef0123",
      decision: "approved",
      phase: "APPROVED",
      allowed_tools: ["prepare_confirmation"],
    }),
    confirm: vi.fn().mockResolvedValue({
      ok: true,
      replayed: false,
      outcome: "REPAIR_AUTHORISED",
      receipt: receipt().receipt,
    }),
    getReceipt: vi.fn().mockResolvedValue(receipt()),
    getReport: vi.fn().mockResolvedValue({
      ok: true,
      work_order_id: "WO-4412",
      status: "completed",
      summary: "Service report for WO-4412.",
      gross_paise: 640000,
      credit_paise: 0,
      net_paise: 640000,
      client_name: "Aurora Mall",
      serial_no: "VRF-02",
      equipment_model: "VRF",
      symptom: null,
      site_name: null,
      site_address: null,
      scheduled_from: null,
      scheduled_to: null,
      notes: "",
      lines: [],
      signoff: null,
      photos: [],
      report_version: 0,
      photo_limits: { per_kind: 3, max_bytes: 5242880 },
    }),
    saveReportNotes: vi.fn().mockResolvedValue({ ok: true, report_version: 2 }),
    addReportPhoto: vi.fn().mockResolvedValue({ ok: true, report_version: 2, photo_id: "p1" }),
    signOffReport: vi.fn().mockResolvedValue({ ok: true, replayed: false, report_version: 2 }),
    createReportLink: vi.fn().mockResolvedValue({
      ok: true,
      link_id: "L1",
      token: "tok123",
      expires_at: "2026-12-09T00:00:00Z",
    }),
    listReportLinks: vi.fn().mockResolvedValue({ ok: true, links: [] }),
    revokeReportLink: vi.fn().mockResolvedValue({ ok: true, replayed: false }),
    resetDemo: vi.fn().mockResolvedValue({ ok: true, reset: true }),
    getJobActions: vi.fn().mockResolvedValue([]),
    getJobTimeline: vi.fn().mockResolvedValue({
      work_order_id: "WO-4412",
      audience: "internal",
      entries: [],
      truncated: false,
    }),
    getDashboard: vi.fn().mockResolvedValue(managerDashboard()),
    listErpDeliveries: vi.fn().mockResolvedValue([]),
    retryErpDelivery: vi.fn().mockResolvedValue({ ok: true, event_id: "E1", status: "PENDING" }),
    runStress: vi.fn().mockResolvedValue({
      ok: true,
      scenario: "stale_approval",
      blocked: true,
      code: "APPROVAL_REQUIRED",
    }),
    listUsers: vi.fn().mockResolvedValue({
      users: [
        {
          id: "U-RAVI",
          org_id: "ORG",
          email: "ravi@coolserv.demo",
          name: "Ravi",
          phone: null,
          role: "technician",
          status: "active",
          language: "hi-en",
          van_warehouse_id: "VAN-1",
          depot_warehouse_id: null,
          default_tech_cap_paise: null,
          employee_code: null,
          territory: null,
          approval_limit_paise: null,
        },
      ],
      warehouses: [{ id: "VAN-1", name: "Van 1", kind: "van" }],
    }),
    inviteUser: vi
      .fn()
      .mockImplementation((body: { name: string; role: string }) =>
        Promise.resolve({ id: "U-NEW", name: body.name, role: body.role }),
      ),
    updateUser: vi.fn().mockResolvedValue({}),
    listAdminWorkOrders: vi.fn().mockResolvedValue({
      work_orders: [
        dispatchOrder(),
        dispatchOrder({
          work_order_id: "WO-4420",
          serial_no: "VRF-05",
          assigned_to: null,
          assigned_to_name: null,
        }),
        dispatchOrder({ work_order_id: "WO-4301", status: "completed" }),
      ],
      clients: [{ id: "CL-01", name: "Aurora Mall", preapproval_cap_paise: 800000 }],
      equipment: [
        { serial_no: "VRF-02", client_id: "CL-01", contract_id: null, model: "VRF outdoor unit" },
      ],
    }),
    createWorkOrder: vi.fn().mockResolvedValue(dispatchOrder({ work_order_id: "WO-4500" })),
    listRecentEvents: vi.fn().mockResolvedValue([]),
    editJobDetails: vi.fn().mockResolvedValue(dispatchOrder({ details_version: 2 })),
    assignWorkOrder: vi.fn().mockResolvedValue({ id: "WO-4412", assigned_to: "U-RAVI" }),
    listJobs: vi.fn().mockResolvedValue(opts.jobs ?? [job()]),
    getJob: vi.fn().mockResolvedValue(context()),
    getDraft: vi.fn().mockResolvedValue(opts.draft ?? draft()),
  };
  const voice = {
    start: vi.fn().mockResolvedValue(undefined),
    stop: vi.fn(),
    pttDown: vi.fn(),
    pttUp: vi.fn(),
    setMode: vi.fn(),
    tapConfirm: vi.fn(),
  };
  let handlers: StreamHandlers | null = null;
  let dispatch: (action: VoiceAction) => void = () => {};
  const services: Services = {
    api,
    stream: (h) => {
      handlers = h;
      h.onStatus("open");
      return new Promise(() => {});
    },
    createVoice: (_workOrderId, d) => {
      dispatch = d;
      return voice;
    },
  };
  return {
    services,
    api,
    voice,
    emit: (event) => act(() => handlers?.onEvent(event)),
    resync: () => act(() => handlers?.onResync()),
    voiceDispatch: (action) => act(() => dispatch(action)),
  };
}

export function renderWith(fake: Fakes, ui: ReactElement, route = "/") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <ServicesProvider value={fake.services}>{ui}</ServicesProvider>
    </MemoryRouter>,
  );
}
