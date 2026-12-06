import type { components, paths } from "../api/schema.gen";
import type { AdminUsersResponse, InviteUserPayload, UpdateUserPayload, UserAccount } from "./auth";

export type JobSummary = components["schemas"]["JobSummary"];
export type JobContext = components["schemas"]["JobContext"];
export type DraftView = components["schemas"]["DraftView"];
export type DraftLine = components["schemas"]["DraftLine"];
export type PendingApprovals =
  paths["/v1/approvals"]["get"]["responses"][200]["content"]["application/json"];
export type ApprovalItem = PendingApprovals["items"][number];
export type Dashboard = components["schemas"]["Dashboard"];
export type ErpDelivery = components["schemas"]["ErpDelivery"];
export type ApprovalDecision = NonNullable<
  paths["/v1/drafts/{draft_id}/approve"]["post"]["requestBody"]
>["content"]["application/json"];
export type ApprovalReply =
  paths["/v1/drafts/{draft_id}/approve"]["post"]["responses"][200]["content"]["application/json"];
export type ConfirmationRequest = NonNullable<
  paths["/v1/drafts/{draft_id}/confirm"]["post"]["requestBody"]
>["content"]["application/json"];
export type CommitReply =
  paths["/v1/drafts/{draft_id}/confirm"]["post"]["responses"][200]["content"]["application/json"];
export type PickupResult = components["schemas"]["PickupResult"];
export type ProcurementReceived = components["schemas"]["ProcurementReceived"];
export type InvoiceView = components["schemas"]["InvoiceView"];
export type InvoiceReview = components["schemas"]["InvoiceReview"];
export type InvoiceSubmitted = components["schemas"]["InvoiceSubmitted"];
export type ClientTax = components["schemas"]["ClientTax"];
export type ReceiptView =
  paths["/v1/receipts/{operation_id}"]["get"]["responses"][200]["content"]["application/json"];

// Core's error body (docs/api.md). Routes answer 401 and 403 with FastAPI's `{detail}` instead.
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null,
    message: string,
  ) {
    super(message);
  }
}

// FastAPI's `detail` is a string for most errors, an object for a route that sends its own body
// (the stock refresh answers `{code, message}`), and a list for a request it could not parse.
export function errorDetail(detail: unknown): { code?: string; message?: string } {
  if (typeof detail === "string") return { message: detail };
  if (Array.isArray(detail)) {
    const text = detail
      .map((item) => (item && typeof item === "object" ? (item as { msg?: unknown }).msg : item))
      .filter((item): item is string => typeof item === "string");
    return text.length > 0 ? { message: text.join(". ") } : {};
  }
  if (detail && typeof detail === "object") {
    const { code, message } = detail as { code?: unknown; message?: unknown };
    return {
      ...(typeof code === "string" ? { code } : {}),
      ...(typeof message === "string" ? { message } : {}),
    };
  }
  return {};
}

// The service report (change request 40). `ReportDoc` is what both the staff report and the
// customer link carry; the staff report adds the version and the money split.
export interface ReportLine {
  name: string;
  unit: string;
  qty: number;
  billable: boolean;
  amount_paise: number;
}

export interface ReportPhoto {
  id: string;
  kind: "before" | "after";
  url: string | null;
}

export interface ReportSignoff {
  name: string;
  kind: "drawn" | "typed";
  data: string;
  at: string;
}

export interface ReportDoc {
  work_order_id: string;
  client_name: string;
  serial_no: string;
  equipment_model: string;
  symptom: string | null;
  site_name: string | null;
  site_address: string | null;
  scheduled_from: string | null;
  scheduled_to: string | null;
  notes: string;
  lines: ReportLine[];
  net_paise: number;
  signoff: ReportSignoff | null;
  photos: ReportPhoto[];
}

export interface ServiceReport extends ReportDoc {
  ok: true;
  status: string;
  summary: string;
  gross_paise: number;
  credit_paise: number;
  report_version: number;
  photo_limits: { per_kind: number; max_bytes: number };
}

export interface CustomerReport extends ReportDoc {
  ok: true;
  timeline: TimelineEntry[];
  expires_at: string;
}

export interface ReportLink {
  link_id: string;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  active: boolean;
}

export interface SignoffPayload {
  name: string;
  signature_kind: "drawn" | "typed";
  signature_data: string;
}

export interface StressResult {
  ok: true;
  scenario: string;
  blocked: boolean;
  code: string;
}

export interface RecentEvent {
  event: string;
  work_order_id: string;
  correlation_id: string;
  version: number | null;
  decision: string | null;
  at: string;
}

export interface DispatchWorkOrder {
  work_order_id: string;
  client_id: string;
  client_name: string;
  serial_no: string;
  equipment_model: string;
  assigned_to: string | null;
  assigned_to_name: string | null;
  status: string;
  tech_cap_paise: number;
  version: number;
  priority: "low" | "normal" | "high" | "urgent";
  notes: string | null;
  created_by: string | null;
  created_at: string;
  // Job detail (change request 36). The pool list never carries the contact.
  symptom: string | null;
  site_name: string | null;
  site_address: string | null;
  contact_name: string | null;
  contact_phone: string | null;
  scheduled_from: string | null;
  scheduled_to: string | null;
  sla_due_at: string;
  details_version: number;
}

export interface JobDetailFields {
  symptom?: string | null;
  site_name?: string | null;
  site_address?: string | null;
  contact_name?: string | null;
  contact_phone?: string | null;
  scheduled_from?: string | null;
  scheduled_to?: string | null;
}

export interface EditJobDetailsPayload extends JobDetailFields {
  expected_version: number;
}

export interface ClientSummary {
  id: string;
  name: string;
  preapproval_cap_paise: number;
}

export interface EquipmentSummary {
  serial_no: string;
  client_id: string;
  contract_id: string | null;
  model: string;
}

export interface AdminWorkOrdersResponse {
  work_orders: DispatchWorkOrder[];
  clients: ClientSummary[];
  equipment: EquipmentSummary[];
}

export interface CreateWorkOrderPayload extends JobDetailFields {
  client_id: string;
  serial_no: string;
  assigned_to?: string | null;
  tech_cap_paise?: number | null;
  priority?: "low" | "normal" | "high" | "urgent";
  notes?: string | null;
  idempotency_key?: string;
}

export interface AssignWorkOrderPayload {
  technician_id: string | null;
  expected_version?: number;
  supersede_draft?: boolean;
}

export interface WorkOrderTurn {
  id: string;
  speaker: "user" | "model";
  text: string;
  created_at: string;
}

// One step the agent took or one decision the server made (GET /v1/jobs/{id}/actions).
export interface AgentAction {
  seq: number;
  at: string;
  kind: "heard" | "tool_call" | "decision" | "human" | "confirmation" | "commit" | "erp";
  outcome: "info" | "allowed" | "refused";
  summary: string;
  code: string | null;
  reason: string | null;
  version: number | null;
}

// One line of the job history (GET /v1/jobs/{id}/timeline, change request 38).
export type TimelineKind =
  | "created"
  | "scheduled"
  | "details_edited"
  | "draft_proposed"
  | "approval_requested"
  | "approved"
  | "rejected"
  | "read_back"
  | "confirmed"
  | "visit_authorised"
  | "pickup"
  | "cancelled"
  | "completed"
  | "credit_note"
  | "erp_pending"
  | "erp_synced"
  | "erp_failed"
  | "erp_retried"
  | "invoice";

export interface TimelineEntry {
  id: string;
  at: string;
  kind: TimelineKind;
  summary: string;
  actor_role: string | null;
  actor_name: string | null;
  note: string | null;
  error: string | null;
  refs: string[];
}

export interface JobTimeline {
  work_order_id: string;
  audience: "internal" | "customer";
  entries: TimelineEntry[];
  truncated: boolean;
}

export interface Api {
  listJobs(): Promise<JobSummary[]>;
  getJob(workOrderId: string): Promise<JobContext>;
  getDraft(draftId: string): Promise<DraftView>;
  listApprovals(): Promise<PendingApprovals>;
  decideApproval(draftId: string, decision: ApprovalDecision): Promise<ApprovalReply>;
  confirm(draftId: string, request: ConfirmationRequest): Promise<CommitReply>;
  getReceipt(operationId: string): Promise<ReceiptView>;
  collectParts?(workOrderId: string, expectedWorkOrderVersion: number): Promise<PickupResult>;
  markPartReceived?(
    workOrderId: string,
    lineNo: number,
    body: { expected_work_order_version: number; original_operation_id: string },
  ): Promise<ProcurementReceived>;
  listInvoices?(state?: string, limit?: number): Promise<InvoiceReview[]>;
  submitInvoice?(workOrderId: string): Promise<InvoiceSubmitted>;
  setClientTax?(
    clientId: string,
    body: { gstin: string | null; place_of_supply: string | null },
  ): Promise<ClientTax>;
  getReport?(workOrderId: string): Promise<ServiceReport>;
  saveReportNotes?(
    workOrderId: string,
    expectedVersion: number,
    notes: string,
  ): Promise<{ ok: true; report_version: number }>;
  addReportPhoto?(
    workOrderId: string,
    kind: "before" | "after",
    file: Blob,
  ): Promise<{ ok: true; report_version: number; photo_id: string }>;
  signOffReport?(
    workOrderId: string,
    expectedVersion: number,
    body: SignoffPayload,
  ): Promise<{ ok: true; replayed: boolean; report_version: number }>;
  createReportLink?(
    workOrderId: string,
    hours: number,
  ): Promise<{ ok: true; link_id: string; token: string; expires_at: string }>;
  listReportLinks?(workOrderId: string): Promise<{ ok: true; links: ReportLink[] }>;
  revokeReportLink?(workOrderId: string, linkId: string): Promise<{ ok: true; replayed: boolean }>;
  resetDemo?(): Promise<{ ok: true; reset: boolean }>;
  runStress?(name: string): Promise<StressResult>;
  updatePreferences?(body: { language?: string; phone?: string | null }): Promise<UserAccount>;
  listUsers?(params?: { role?: string; status?: string }): Promise<AdminUsersResponse>;
  inviteUser?(body: InviteUserPayload): Promise<UserAccount>;
  resendInvite?(userId: string): Promise<{
    user_id: string;
    invite_email_sent: boolean;
    invite_email_status: "disabled" | "accepted" | "failed" | "unknown";
  }>;
  updateUser?(userId: string, body: UpdateUserPayload): Promise<UserAccount>;
  assignWorkOrder?(
    workOrderId: string,
    technicianOrPayload: string | AssignWorkOrderPayload,
  ): Promise<DispatchWorkOrder | { id: string; assigned_to: string }>;
  listAvailableJobs?(): Promise<DispatchWorkOrder[]>;
  claimJob?(workOrderId: string): Promise<DispatchWorkOrder>;
  listAdminWorkOrders?(): Promise<AdminWorkOrdersResponse>;
  createWorkOrder?(body: CreateWorkOrderPayload): Promise<DispatchWorkOrder>;
  editJobDetails?(workOrderId: string, body: EditJobDetailsPayload): Promise<DispatchWorkOrder>;
  getJobTurns?(workOrderId: string): Promise<WorkOrderTurn[]>;
  getJobActions?(workOrderId: string): Promise<AgentAction[]>;
  getJobTimeline?(workOrderId: string, audience?: "internal" | "customer"): Promise<JobTimeline>;
  getDashboard?(): Promise<Dashboard>;
  listRecentEvents?(limit?: number): Promise<RecentEvent[]>;
  listErpDeliveries?(status?: "failed" | "stuck" | "all", limit?: number): Promise<ErpDelivery[]>;
  retryErpDelivery?(eventId: string): Promise<{ ok: true; event_id: string; status: string }>;
  getMe?(): Promise<UserAccount>;
}

export function createApi(token: string, fetchFn: typeof fetch = fetch): Api {
  async function request<T>(path: string, body?: unknown, raw?: Blob): Promise<T> {
    const response = await fetchFn(`/v1${path}`, {
      headers: {
        Authorization: `Bearer ${token}`,
        ...(raw
          ? { "Content-Type": raw.type || "application/octet-stream" }
          : body === undefined
            ? {}
            : { "Content-Type": "application/json" }),
      },
      ...(raw
        ? { method: "POST", body: raw }
        : body === undefined
          ? {}
          : { method: "POST", body: JSON.stringify(body) }),
    });
    if (!response.ok) {
      const body = (await response.json().catch(() => ({}))) as {
        code?: string;
        message?: string;
        detail?: unknown;
      };
      const detail = errorDetail(body.detail);
      throw new ApiError(
        response.status,
        body.code ?? detail.code ?? null,
        body.message ?? detail.message ?? response.statusText,
      );
    }
    return (await response.json()) as T;
  }

  return {
    listJobs: () => request("/jobs"),
    getJob: (id) => request(`/jobs/${encodeURIComponent(id)}`),
    getDraft: (id) => request(`/drafts/${encodeURIComponent(id)}`),
    listApprovals: () => request("/approvals"),
    decideApproval: (id, body) => request(`/drafts/${encodeURIComponent(id)}/approve`, body),
    confirm: (id, body) => request(`/drafts/${encodeURIComponent(id)}/confirm`, body),
    getReceipt: (id) => request(`/receipts/${encodeURIComponent(id)}`),
    collectParts: (id, version) =>
      request(`/jobs/${encodeURIComponent(id)}/pickup`, { expected_work_order_version: version }),
    markPartReceived: (id, lineNo, body) =>
      request(`/admin/work-orders/${encodeURIComponent(id)}/procurement/${lineNo}/received`, body),
    listInvoices: (state = "draft_pending_review", limit = 50) =>
      request(`/admin/invoices?state=${state}&limit=${limit}`),
    submitInvoice: (id) =>
      request(`/admin/work-orders/${encodeURIComponent(id)}/invoice/submit`, {}),
    setClientTax: (clientId, body) =>
      request(`/admin/clients/${encodeURIComponent(clientId)}/tax`, body),
    getReport: (wo) => request(`/reports/${encodeURIComponent(wo)}`),
    saveReportNotes: (wo, expected_version, notes) =>
      request(`/reports/${encodeURIComponent(wo)}/notes`, { expected_version, notes }),
    addReportPhoto: (wo, kind, file) =>
      request(`/reports/${encodeURIComponent(wo)}/photos?kind=${kind}`, undefined, file),
    signOffReport: (wo, expected_version, body) =>
      request(`/reports/${encodeURIComponent(wo)}/signoff`, { expected_version, ...body }),
    createReportLink: (wo, hours) =>
      request(`/admin/reports/${encodeURIComponent(wo)}/links`, { hours }),
    listReportLinks: (wo) => request(`/admin/reports/${encodeURIComponent(wo)}/links`),
    revokeReportLink: (wo, linkId) =>
      request(
        `/admin/reports/${encodeURIComponent(wo)}/links/${encodeURIComponent(linkId)}/revoke`,
        {},
      ),
    resetDemo: () => request("/admin/reset", {}),
    runStress: (name) => request(`/admin/stress/${encodeURIComponent(name)}`, {}),
    updatePreferences: (body) => request("/me/preferences", body),
    listUsers: (params) => {
      const qs = new URLSearchParams();
      if (params?.role) qs.set("role", params.role);
      if (params?.status) qs.set("status", params.status);
      const suffix = qs.toString() ? `?${qs.toString()}` : "";
      return request(`/admin/users${suffix}`);
    },
    inviteUser: (body) => request("/admin/users", body),
    resendInvite: (userId) =>
      request(`/admin/users/${encodeURIComponent(userId)}/resend-invite`, {}),
    updateUser: (userId, body) => request(`/admin/users/${encodeURIComponent(userId)}`, body),
    assignWorkOrder: (workOrderId, technicianOrPayload) =>
      request(
        `/admin/work-orders/${encodeURIComponent(workOrderId)}/assign`,
        typeof technicianOrPayload === "string"
          ? { technician_id: technicianOrPayload }
          : technicianOrPayload,
      ),
    listAvailableJobs: () => request("/jobs/available"),
    claimJob: (workOrderId) => request(`/jobs/${encodeURIComponent(workOrderId)}/claim`, {}),
    listAdminWorkOrders: () => request("/admin/work-orders"),
    createWorkOrder: (body) => request("/admin/work-orders", body),
    editJobDetails: (workOrderId, body) =>
      request(`/admin/work-orders/${encodeURIComponent(workOrderId)}/details`, body),
    getJobTurns: (workOrderId) => request(`/jobs/${encodeURIComponent(workOrderId)}/turns`),
    getJobActions: (workOrderId) => request(`/jobs/${encodeURIComponent(workOrderId)}/actions`),
    getJobTimeline: (workOrderId, audience = "internal") =>
      request(`/jobs/${encodeURIComponent(workOrderId)}/timeline?audience=${audience}`),
    getDashboard: () => request("/dashboard"),
    listRecentEvents: (limit = 50) => request(`/admin/events?limit=${limit}`),
    listErpDeliveries: (status = "failed", limit = 50) =>
      request(`/admin/erp-deliveries?status=${status}&limit=${limit}`),
    retryErpDelivery: (eventId) =>
      request(`/admin/erp-deliveries/${encodeURIComponent(eventId)}/retry`, {}),
    getMe: () => request("/auth/me"),
  };
}

// The customer link needs no login, so it is a plain read with no token.
export async function fetchCustomerReport(
  token: string,
  fetchFn: typeof fetch = fetch,
): Promise<CustomerReport> {
  const response = await fetchFn(`/v1/public/reports/${encodeURIComponent(token)}`);
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { code?: string; message?: string };
    throw new ApiError(response.status, body.code ?? null, body.message ?? response.statusText);
  }
  return (await response.json()) as CustomerReport;
}
