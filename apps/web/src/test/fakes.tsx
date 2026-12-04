import { act, render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type {
  Api,
  ApprovalItem,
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
  requested_at: "2026-12-03T10:00:00Z",
  reasons: [
    {
      rule: "R08",
      severity: "warn",
      code: "TECH_CAP_EXCEEDED",
      message: "Customer charge exceeds technician limit",
    },
  ],
  lines: draft().lines.map((line) => ({ ...line, qty: 2000, amount_paise: 640000 })),
  total_paise: 640000,
  caps: { tech_cap_paise: 300000, client_cap_paise: 800000, committed_paise: 0 },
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

export interface Fakes {
  services: Services;
  api: { [K in keyof Api]: ReturnType<typeof vi.fn> };
  voice: { [K in keyof VoiceController]: ReturnType<typeof vi.fn> };
  emit(event: CoreEvent): void;
  resync(): void;
  voiceDispatch(action: VoiceAction): void;
}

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
    }),
    resetDemo: vi.fn().mockResolvedValue({ ok: true, reset: true }),
    getJobActions: vi.fn().mockResolvedValue([]),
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

export function renderWith(fake: Fakes, ui: ReactElement) {
  return render(
    <MemoryRouter>
      <ServicesProvider value={fake.services}>{ui}</ServicesProvider>
    </MemoryRouter>,
  );
}
