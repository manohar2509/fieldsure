import { act, render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type { Api, DraftView, JobContext, JobSummary } from "../core/api";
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
      qty: 3000,
      billable: true,
      coverage: "excluded",
      rate_paise: 320,
      amount_paise: 960000,
    },
  ],
  notes: "",
  total_paise: 960000,
  findings: [],
  approvals: [],
  allowed_tools: ["apply_draft_patch"],
  ...over,
});

export const context = (): JobContext => ({
  ok: true,
  work_order_id: "WO-4412",
  status: "open",
  client_id: "CL-01",
  client_name: "Aurora Mall",
  serial_no: "VRF-02",
  contract_id: "C7",
  coverage: [{ part_id: "PT-01", covered: true }],
  tech_cap_paise: 500000,
  client_preapproval_cap_paise: 2500000,
  stock: [{ warehouse_id: "V-17", warehouse_kind: "van", part_id: "RF-410A", available: 5000 }],
  draft_id: "D-1",
  draft_version: 2,
  phase: "DRAFTING",
  allowed_tools: [],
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
