import { useEffect, useState, type FormEvent } from "react";
import {
  ApiError,
  type Api,
  type ClientSummary,
  type DispatchWorkOrder,
  type EquipmentSummary,
} from "../core/api";
import type { UserAccount } from "../core/auth";
import { formatRupeesShort } from "../core/money";
import { Chip, type Tone } from "./ui/Chip";
import { DataTable, type Column } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { LoadState } from "./dash/LoadState";
import { Sheet } from "./ui/Sheet";
import { ToastRegion, useToasts } from "./ui/Toasts";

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

export function OpsDispatchPanel({ api, onChanged }: { api: Api; onChanged(): void }) {
  const [workOrders, setWorkOrders] = useState<DispatchWorkOrder[]>([]);
  const [clients, setClients] = useState<ClientSummary[]>([]);
  const [equipment, setEquipment] = useState<EquipmentSummary[]>([]);
  const [techs, setTechs] = useState<UserAccount[]>([]);
  const [reloadKey, setReloadKey] = useState(0);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "failed">("loading");
  const [showCreate, setShowCreate] = useState(false);
  const [assignTarget, setAssignTarget] = useState<DispatchWorkOrder | null>(null);
  const [busy, setBusy] = useState(false);
  const { toasts, push, dismiss } = useToasts();

  const [clientId, setClientId] = useState("");
  const [serialNo, setSerialNo] = useState("");
  const [assignedTo, setAssignedTo] = useState("");
  const [priority, setPriority] = useState<DispatchWorkOrder["priority"]>("normal");
  const [notes, setNotes] = useState("");
  const [idemKey, setIdemKey] = useState("");

  const [nextTechId, setNextTechId] = useState("");
  const [supersedeDraft, setSupersedeDraft] = useState(false);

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
        push(err instanceof Error ? err.message : "Could not load dispatch queue", true);
      });
    return () => {
      active = false;
    };
  }, [api, reloadKey, push]);

  const clientEquipment = equipment.filter((e) => !clientId || e.client_id === clientId);

  function openCreateSheet() {
    const defaultClient = clients[0]?.id ?? "";
    const defaultEquip = equipment.find((e) => e.client_id === defaultClient)?.serial_no ?? "";
    setClientId(defaultClient);
    setSerialNo(defaultEquip);
    setAssignedTo("");
    setPriority("normal");
    setNotes("");
    setIdemKey(`wo-${Date.now()}`);
    setShowCreate(true);
  }

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    if (!api.createWorkOrder) return;
    setBusy(true);
    try {
      const created = await api.createWorkOrder({
        client_id: clientId,
        serial_no: serialNo,
        assigned_to: assignedTo || null,
        priority,
        notes: notes.trim() || null,
        idempotency_key: idemKey || undefined,
      });
      setShowCreate(false);
      push(
        created.assigned_to
          ? `Posted ${created.work_order_id} and assigned to ${created.assigned_to_name ?? created.assigned_to}`
          : `Posted ${created.work_order_id} to the open dispatch pool`,
      );
      setReloadKey((k) => k + 1);
      onChanged();
    } catch (err) {
      push(err instanceof Error ? err.message : "Could not create work order", true);
    } finally {
      setBusy(false);
    }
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
      push(
        nextTechId
          ? `Assigned ${assignTarget.work_order_id} to ${nextTechId}`
          : `Moved ${assignTarget.work_order_id} to the open pool`,
      );
      setReloadKey((k) => k + 1);
      onChanged();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Could not update assignment";
      push(msg, true);
    } finally {
      setBusy(false);
    }
  }

  const openPool = workOrders.filter((w) => !w.assigned_to && w.status === "open");
  const assigned = workOrders.filter((w) => Boolean(w.assigned_to) || w.status !== "open");

  const columns: Column<DispatchWorkOrder>[] = [
    {
      key: "id",
      header: "Work order",
      title: true,
      cell: (w) => (
        <span className="person">
          <strong>{w.work_order_id}</strong>
          <span className="email">{w.serial_no}</span>
        </span>
      ),
    },
    {
      key: "client",
      header: "Client",
      cell: (w) => w.client_name,
    },
    {
      key: "priority",
      header: "Priority",
      cell: (w) => <Chip tone={PRIORITY_TONE[w.priority]}>{w.priority}</Chip>,
    },
    {
      key: "assignee",
      header: "Assigned to",
      cell: (w) =>
        w.assigned_to ? (
          `${w.assigned_to_name ?? w.assigned_to} (${w.assigned_to})`
        ) : (
          <Chip tone="warn">Open pool</Chip>
        ),
    },
    {
      key: "status",
      header: "Status",
      cell: (w) => (
        <Chip tone={STATUS_TONE[w.status] ?? "neutral"}>
          {w.status.replace("_", " ")} · v{w.version}
        </Chip>
      ),
    },
    {
      key: "cap",
      header: "Tech cap",
      cell: (w) => formatRupeesShort(w.tech_cap_paise),
    },
    {
      key: "action",
      header: "Dispatch",
      actions: true,
      cell: (w) =>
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
        ),
    },
  ];

  if (!api.listAdminWorkOrders) {
    return (
      <EmptyState icon="wrench" title="Dispatch API unavailable.">
        Connect to Core to post and assign work orders.
      </EmptyState>
    );
  }

  return (
    <div className="stack-lg">
      <section className="card" aria-labelledby="dispatch-heading">
        <div className="section-title">
          <div>
            <h2 id="dispatch-heading">Work order dispatch</h2>
            <p className="muted">
              Post jobs directly to a technician or leave them in the open pool for self-claim.
            </p>
          </div>
          {api.createWorkOrder && (
            <button type="button" className="primary" onClick={openCreateSheet}>
              Post work order
            </button>
          )}
        </div>

        <LoadState
          state={loadState}
          what="The dispatch queue"
          onRetry={() => {
            setLoadState("loading");
            setReloadKey((k) => k + 1);
          }}
        />
        {loadState === "ready" && (
          <>
            <h3>Open pool ({openPool.length})</h3>
            {openPool.length === 0 ? (
              <p className="muted">No unclaimed work orders in the open pool.</p>
            ) : (
              <DataTable
                caption="Open dispatch pool"
                columns={columns}
                rows={openPool}
                rowKey={(w) => w.work_order_id}
              />
            )}

            <h3>Assigned & active ({assigned.length})</h3>
            {assigned.length === 0 ? (
              <p className="muted">No assigned work orders yet.</p>
            ) : (
              <DataTable
                caption="Assigned work orders"
                columns={columns}
                rows={assigned}
                rowKey={(w) => w.work_order_id}
              />
            )}
          </>
        )}
      </section>

      {showCreate && (
        <Sheet title="Post work order" closeLabel="Cancel" onClose={() => setShowCreate(false)}>
          <form className="stack-md" onSubmit={(e) => void handleCreate(e)}>
            <label>
              Client
              <select
                aria-label="Dispatch client"
                value={clientId}
                onChange={(e) => {
                  const nextClient = e.target.value;
                  setClientId(nextClient);
                  const firstEquip =
                    equipment.find((eq) => eq.client_id === nextClient)?.serial_no ?? "";
                  setSerialNo(firstEquip);
                }}
                required
              >
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.id})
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
                    {t.name} ({t.id})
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
                <option value="low">Low</option>
                <option value="normal">Normal</option>
                <option value="high">High</option>
                <option value="urgent">Urgent</option>
              </select>
            </label>
            <label>
              Notes
              <input
                aria-label="Dispatch notes"
                placeholder="Optional site instructions"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </label>
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "Posting..." : "Post work order"}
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
              Current version: v{assignTarget.version} · {assignTarget.client_name} (
              {assignTarget.serial_no})
            </p>
            <label>
              Technician
              <select
                aria-label="Assign technician"
                value={nextTechId}
                onChange={(e) => setNextTechId(e.target.value)}
              >
                <option value="">Return to open pool (unassigned)</option>
                {techs.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.id})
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
              Supersede any active draft on this work order
            </label>
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "Saving..." : "Save assignment"}
            </button>
          </form>
        </Sheet>
      )}

      <ToastRegion toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
