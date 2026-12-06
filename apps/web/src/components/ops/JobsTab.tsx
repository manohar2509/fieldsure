import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import {
  ApiError,
  type Api,
  type ClientSummary,
  type DispatchWorkOrder,
  type EquipmentSummary,
  type JobSummary,
} from "../../core/api";
import type { UserAccount } from "../../core/auth";
import { ageLabel, secondsSince } from "../../core/dashboard";
import {
  filterJobs,
  isPool,
  PAGE_SIZE,
  paginate,
  PRIORITY_WORD,
  statusWord,
  type JobFilter,
} from "../../core/opsModel";
import { LoadState } from "../dash/LoadState";
import { Chip, type Tone } from "../ui/Chip";
import { DataTable, type Column } from "../ui/DataTable";
import { EmptyState } from "../ui/EmptyState";
import { Sheet } from "../ui/Sheet";
import { ToastRegion, useToasts } from "../ui/Toasts";
import { useNarrow } from "../ui/useNarrow";
import { InvoiceReviewPanel } from "./InvoiceReviewPanel";
import { JobDetail } from "./JobDetail";
import {
  detailFromJob,
  detailPayload,
  detailProblem,
  emptyDetail,
  JobDetailFieldsForm,
  type JobDetailValues,
} from "./JobDetailForm";

const PRIORITY_TONE: Record<DispatchWorkOrder["priority"], Tone> = {
  low: "neutral",
  normal: "info",
  high: "warn",
  urgent: "stop",
};

const STATUS_TONE: Record<string, Tone> = {
  open: "info",
  authorised: "ok",
  completion_review: "warn",
  completed: "ok",
  cancelled: "stop",
};

const FILTERS: { id: JobFilter; label: string }[] = [
  { id: "active", label: "Active" },
  { id: "closed", label: "Completed or cancelled" },
  { id: "all", label: "All" },
];

export function JobsTab({
  api,
  jobs,
  tick,
  onChanged,
}: {
  api: Api;
  jobs: JobSummary[];
  tick: number;
  onChanged(): void;
}) {
  const narrow = useNarrow();
  const [workOrders, setWorkOrders] = useState<DispatchWorkOrder[]>([]);
  const [clients, setClients] = useState<ClientSummary[]>([]);
  const [equipment, setEquipment] = useState<EquipmentSummary[]>([]);
  const [techs, setTechs] = useState<UserAccount[]>([]);
  const [reloadKey, setReloadKey] = useState(0);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "failed">("loading");
  const [showCreate, setShowCreate] = useState(false);
  const [assignTarget, setAssignTarget] = useState<DispatchWorkOrder | null>(null);
  const [detail, setDetail] = useState<JobDetailValues>(emptyDetail);
  const [editTarget, setEditTarget] = useState<DispatchWorkOrder | null>(null);
  const [busy, setBusy] = useState(false);
  const { toasts, push, dismiss } = useToasts();

  const [filter, setFilter] = useState<JobFilter>("active");
  const [technician, setTechnician] = useState("");
  const [client, setClient] = useState("");
  const [text, setText] = useState("");
  const [page, setPage] = useState(1);
  const [params] = useSearchParams();
  const [chosen, setChosen] = useState<string | null>(params.get("job"));

  const [clientId, setClientId] = useState("");
  const [serialNo, setSerialNo] = useState("");
  const [assignedTo, setAssignedTo] = useState("");
  const [priority, setPriority] = useState<DispatchWorkOrder["priority"]>("normal");
  const [notes, setNotes] = useState("");
  const [idemKey, setIdemKey] = useState("");
  const [nextTechId, setNextTechId] = useState("");
  const [supersedeDraft, setSupersedeDraft] = useState(false);
  const [now] = useState(Date.now);

  useEffect(() => {
    if (!api.listAdminWorkOrders) return;
    let active = true;
    Promise.all([
      api.listAdminWorkOrders(),
      api.listUsers
        ? api.listUsers({ role: "technician" })
        : Promise.resolve({ users: [], warehouses: [] }),
    ])
      .then(([woData, userData]) => {
        if (!active) return;
        setWorkOrders(woData.work_orders);
        setClients(woData.clients);
        setEquipment(woData.equipment);
        setTechs(userData.users.filter((u) => u.status !== "disabled"));
        setLoadState("ready");
      })
      .catch((err) => {
        if (!active) return;
        setLoadState((old) => (old === "ready" ? old : "failed"));
        push(err instanceof Error ? err.message : "Could not load jobs", true);
      });
    return () => {
      active = false;
    };
  }, [api, reloadKey, push]);

  const pool = workOrders.filter(isPool);
  const shown = useMemo(
    () => filterJobs(workOrders, { filter, technician, client, text }),
    [workOrders, filter, technician, client, text],
  );
  const pageOf = paginate(shown, page, narrow ? 10 : PAGE_SIZE);
  const job = workOrders.find((w) => w.work_order_id === chosen) ?? null;
  const clientEquipment = equipment.filter((e) => !clientId || e.client_id === clientId);

  const reset = () => setPage(1);

  function openCreateSheet() {
    const defaultClient = clients[0]?.id ?? "";
    setClientId(defaultClient);
    setSerialNo(equipment.find((e) => e.client_id === defaultClient)?.serial_no ?? "");
    setAssignedTo("");
    setPriority("normal");
    setNotes("");
    setDetail(emptyDetail);
    setIdemKey(`wo-${Date.now()}`);
    setShowCreate(true);
  }

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    if (!api.createWorkOrder) return;
    const problem = detailProblem(detail);
    if (problem) {
      push(problem, true);
      return;
    }
    setBusy(true);
    try {
      const created = await api.createWorkOrder({
        client_id: clientId,
        serial_no: serialNo,
        assigned_to: assignedTo || null,
        priority,
        notes: notes.trim() || null,
        ...detailPayload(detail),
        idempotency_key: idemKey || undefined,
      });
      setShowCreate(false);
      push(
        created.assigned_to
          ? `Posted ${created.work_order_id} and assigned to ${created.assigned_to_name ?? created.assigned_to}`
          : `Posted ${created.work_order_id} to the open pool`,
      );
      setReloadKey((k) => k + 1);
      onChanged();
    } catch (err) {
      push(err instanceof Error ? err.message : "Could not create the work order", true);
    } finally {
      setBusy(false);
    }
  }

  async function handleEdit(event: FormEvent) {
    event.preventDefault();
    if (!api.editJobDetails || !editTarget) return;
    const problem = detailProblem(detail);
    if (problem) {
      push(problem, true);
      return;
    }
    setBusy(true);
    try {
      await api.editJobDetails(editTarget.work_order_id, {
        ...detailPayload(detail),
        expected_version: editTarget.details_version,
      });
      push(`Saved the details of ${editTarget.work_order_id}`);
      setEditTarget(null);
      setReloadKey((k) => k + 1);
      onChanged();
    } catch (err) {
      push(err instanceof Error ? err.message : "Could not save the details", true);
    } finally {
      setBusy(false);
    }
  }

  function openEdit(w: DispatchWorkOrder) {
    setDetail(detailFromJob(w));
    setEditTarget(w);
  }

  async function handleAssign(event: FormEvent) {
    event.preventDefault();
    if (!api.assignWorkOrder || !assignTarget) return;
    setBusy(true);
    try {
      await api.assignWorkOrder(assignTarget.work_order_id, {
        technician_id: nextTechId || null,
        expected_version: assignTarget.version,
        supersede_draft: supersedeDraft,
      });
      setAssignTarget(null);
      setSupersedeDraft(false);
      const name = techs.find((t) => t.id === nextTechId)?.name ?? nextTechId;
      push(
        nextTechId
          ? `Assigned ${assignTarget.work_order_id} to ${name}`
          : `Moved ${assignTarget.work_order_id} to the open pool`,
      );
      setReloadKey((k) => k + 1);
      onChanged();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not update the assignment", true);
    } finally {
      setBusy(false);
    }
  }

  const assignButton = (w: DispatchWorkOrder) =>
    w.status === "open" ? (
      <button
        type="button"
        className="sm"
        onClick={() => {
          setAssignTarget(w);
          setNextTechId(w.assigned_to ?? "");
          setSupersedeDraft(false);
        }}
      >
        {w.assigned_to ? "Reassign" : "Assign"}
      </button>
    ) : (
      <span className="muted">Locked</span>
    );

  const idCell = (w: DispatchWorkOrder) => (
    <button
      type="button"
      className="link-button ops-job-link"
      aria-current={chosen === w.work_order_id ? "true" : undefined}
      onClick={() => setChosen(w.work_order_id)}
    >
      <strong>{w.work_order_id}</strong>
      <span className="email">{w.serial_no}</span>
    </button>
  );

  const poolColumns: Column<DispatchWorkOrder>[] = [
    { key: "id", header: "Work order", title: true, cell: idCell },
    { key: "client", header: "Client", cell: (w) => w.client_name },
    {
      key: "priority",
      header: "Priority",
      cell: (w) => <Chip tone={PRIORITY_TONE[w.priority]}>{PRIORITY_WORD[w.priority]}</Chip>,
    },
    {
      key: "waiting",
      header: "Waiting",
      cell: (w) => ageLabel(secondsSince(w.created_at, now)),
    },
    { key: "action", header: "Dispatch", actions: true, cell: assignButton },
  ];

  const columns: Column<DispatchWorkOrder>[] = [
    { key: "id", header: "Work order", title: true, cell: idCell },
    { key: "client", header: "Client", cell: (w) => w.client_name },
    { key: "tech", header: "Technician", cell: (w) => w.assigned_to_name ?? w.assigned_to ?? "-" },
    {
      key: "status",
      header: "Status",
      cell: (w) => <Chip tone={STATUS_TONE[w.status] ?? "neutral"}>{statusWord(w.status)}</Chip>,
    },
    {
      key: "priority",
      header: "Priority",
      cell: (w) => <Chip tone={PRIORITY_TONE[w.priority]}>{PRIORITY_WORD[w.priority]}</Chip>,
    },
    { key: "action", header: "Dispatch", actions: true, cell: assignButton },
  ];

  if (!api.listAdminWorkOrders) {
    return (
      <EmptyState icon="inbox" title="Dispatch is not available.">
        Connect to Core to post and assign work orders.
      </EmptyState>
    );
  }

  if (job && narrow) {
    return (
      <JobDetail
        job={job}
        summary={jobs.find((j) => j.work_order_id === job.work_order_id)}
        api={api}
        tick={tick}
        narrow
        onChanged={onChanged}
        onEdit={openEdit}
        onClose={() => setChosen(null)}
      />
    );
  }

  return (
    <div className="stack-lg">
      <InvoiceReviewPanel api={api} tick={tick} onChanged={onChanged} />
      <div className="section-title">
        <p className="muted">
          Post a job to a technician or leave it in the open pool for a technician to claim.
        </p>
        {api.createWorkOrder && (
          <button type="button" className="brand primary" onClick={openCreateSheet}>
            Post work order
          </button>
        )}
      </div>
      <LoadState
        state={loadState}
        what="The jobs"
        onRetry={() => {
          setLoadState("loading");
          setReloadKey((k) => k + 1);
        }}
      />
      {loadState === "ready" && (
        <>
          {pool.length > 0 && (
            <section className="card ops-pool" aria-labelledby="pool-heading">
              <div className="section-title">
                <h3 id="pool-heading">Open pool ({pool.length})</h3>
                <span className="muted">Nobody has claimed these yet.</span>
              </div>
              <DataTable
                caption="Open pool"
                columns={poolColumns}
                rows={pool}
                rowKey={(w) => w.work_order_id}
              />
            </section>
          )}
          <div className={job ? "ops-split has-detail" : "ops-split"}>
            <section className="card" aria-labelledby="assigned-heading">
              <div className="section-title">
                <h3 id="assigned-heading">Assigned jobs</h3>
                <span className="muted tnum">
                  {pageOf.total === 0
                    ? "None"
                    : `${pageOf.from} to ${pageOf.to} of ${pageOf.total}`}
                </span>
              </div>
              <div className="ops-toolbar">
                <div className="filter-chips" role="group" aria-label="Show">
                  {FILTERS.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      aria-pressed={filter === item.id}
                      className={`chip-button${filter === item.id ? " on" : ""}`}
                      onClick={() => {
                        setFilter(item.id);
                        reset();
                      }}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
                <div className="ops-filters">
                  <select
                    aria-label="Technician"
                    value={technician}
                    onChange={(e) => {
                      setTechnician(e.target.value);
                      reset();
                    }}
                  >
                    <option value="">All technicians</option>
                    {techs.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Client"
                    value={client}
                    onChange={(e) => {
                      setClient(e.target.value);
                      reset();
                    }}
                  >
                    <option value="">All clients</option>
                    {clients.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  <input
                    type="search"
                    aria-label="Search jobs"
                    placeholder="Search work order, unit or client"
                    value={text}
                    onChange={(e) => {
                      setText(e.target.value);
                      reset();
                    }}
                  />
                </div>
              </div>
              {pageOf.total === 0 ? (
                <p className="muted">No jobs match these filters.</p>
              ) : (
                <DataTable
                  caption="Assigned jobs"
                  columns={columns}
                  rows={pageOf.rows}
                  rowKey={(w) => w.work_order_id}
                />
              )}
              {pageOf.pages > 1 && (
                <nav className="pager" aria-label="Pages">
                  <button
                    type="button"
                    disabled={pageOf.page === 1}
                    onClick={() => setPage(pageOf.page - 1)}
                  >
                    Previous
                  </button>
                  <span className="muted tnum">
                    Page {pageOf.page} of {pageOf.pages}
                  </span>
                  <button
                    type="button"
                    disabled={pageOf.page === pageOf.pages}
                    onClick={() => setPage(pageOf.page + 1)}
                  >
                    Next
                  </button>
                </nav>
              )}
            </section>
            {job && (
              <JobDetail
                job={job}
                summary={jobs.find((j) => j.work_order_id === job.work_order_id)}
                api={api}
                tick={tick}
                narrow={false}
                onChanged={onChanged}
                onEdit={openEdit}
                onClose={() => setChosen(null)}
              />
            )}
          </div>
        </>
      )}

      {showCreate && (
        <Sheet title="Post work order" closeLabel="Cancel" onClose={() => setShowCreate(false)}>
          <form className="stack-md" onSubmit={(e) => void handleCreate(e)}>
            <label>
              Client
              <select
                aria-label="Dispatch client"
                value={clientId}
                onChange={(e) => {
                  const next = e.target.value;
                  setClientId(next);
                  setSerialNo(equipment.find((eq) => eq.client_id === next)?.serial_no ?? "");
                }}
                required
              >
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Equipment
              <select
                aria-label="Dispatch equipment"
                value={serialNo}
                onChange={(e) => setSerialNo(e.target.value)}
                required
              >
                {clientEquipment.map((eq) => (
                  <option key={eq.serial_no} value={eq.serial_no}>
                    {eq.serial_no} · {eq.model}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Assignment
              <select
                aria-label="Dispatch technician"
                value={assignedTo}
                onChange={(e) => setAssignedTo(e.target.value)}
              >
                <option value="">Open pool (technicians can claim)</option>
                {techs.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Priority
              <select
                aria-label="Dispatch priority"
                value={priority}
                onChange={(e) => setPriority(e.target.value as DispatchWorkOrder["priority"])}
              >
                {(Object.keys(PRIORITY_WORD) as DispatchWorkOrder["priority"][]).map((id) => (
                  <option key={id} value={id}>
                    {PRIORITY_WORD[id]}
                  </option>
                ))}
              </select>
            </label>
            <JobDetailFieldsForm value={detail} onChange={setDetail} />
            <label>
              Notes
              <input
                aria-label="Dispatch notes"
                placeholder="Optional site instructions"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </label>
            <button type="submit" className="brand primary" disabled={busy}>
              {busy ? "Posting…" : "Post work order"}
            </button>
          </form>
        </Sheet>
      )}

      {editTarget && (
        <Sheet
          title={`Details of ${editTarget.work_order_id}`}
          closeLabel="Cancel"
          onClose={() => setEditTarget(null)}
        >
          <form className="stack-md" onSubmit={(e) => void handleEdit(e)}>
            <p className="muted">
              {editTarget.client_name} · {editTarget.serial_no}. Changing the details does not
              change any draft or approval.
            </p>
            <JobDetailFieldsForm value={detail} onChange={setDetail} />
            <button type="submit" className="brand primary" disabled={busy}>
              {busy ? "Saving…" : "Save details"}
            </button>
          </form>
        </Sheet>
      )}

      {assignTarget && (
        <Sheet
          title={`Assign ${assignTarget.work_order_id}`}
          closeLabel="Cancel"
          onClose={() => setAssignTarget(null)}
        >
          <form className="stack-md" onSubmit={(e) => void handleAssign(e)}>
            <p className="muted">
              {assignTarget.client_name} · {assignTarget.serial_no}
            </p>
            <label>
              Technician
              <select
                aria-label="Assign technician"
                value={nextTechId}
                onChange={(e) => setNextTechId(e.target.value)}
              >
                <option value="">Return to the open pool (unassigned)</option>
                {techs.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="row">
              <input
                type="checkbox"
                checked={supersedeDraft}
                onChange={(e) => setSupersedeDraft(e.target.checked)}
              />
              Supersede any active draft on this job
            </label>
            <button type="submit" className="brand primary" disabled={busy}>
              {busy ? "Saving…" : "Save assignment"}
            </button>
          </form>
        </Sheet>
      )}

      <ToastRegion toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
