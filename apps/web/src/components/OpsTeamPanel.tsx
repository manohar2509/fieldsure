import { useEffect, useState, type FormEvent } from "react";
import type { Api, JobSummary } from "../core/api";
import type { UserAccount, UserRole, WarehouseSummary } from "../core/auth";
import { formatRupeesShort } from "../core/money";
import { Chip, type Tone } from "./ui/Chip";
import { DataTable, type Column } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { Sheet } from "./ui/Sheet";
import { ToastRegion, useToasts } from "./ui/Toasts";

const ROLE_WORD: Record<UserRole, string> = {
  technician: "Technician",
  manager: "Manager",
  ops: "Ops",
};

const LANGUAGE_WORD: Record<string, string> = {
  "hi-en": "Hinglish",
  "te-en": "Telugu and English",
  en: "English",
};

const STATUS_TONE: Record<string, Tone> = { active: "ok", invited: "info", disabled: "stop" };
const STATUS_WORD: Record<string, string> = {
  active: "Active",
  invited: "Invited",
  disabled: "Disabled",
};

export function inviteLink(email: string): string {
  return `${window.location.origin}/login?email=${encodeURIComponent(email)}`;
}

export function OpsTeamPanel({
  api,
  jobs,
  onAssigned,
}: {
  api: Api;
  jobs: JobSummary[];
  onAssigned(): void;
}) {
  const [users, setUsers] = useState<UserAccount[]>([]);
  const [warehouses, setWarehouses] = useState<WarehouseSummary[]>([]);
  const { toasts, push, dismiss } = useToasts();
  const setError = (text: string | null) => {
    if (text) push(text, true);
  };
  const setNotice = (text: string | null) => {
    if (text) push(text);
  };
  const [invited, setInvited] = useState<{ name: string; email: string; role: UserRole } | null>(
    null,
  );
  const [confirmDisable, setConfirmDisable] = useState<UserAccount | null>(null);

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<UserRole>("technician");
  const [language, setLanguage] = useState("hi-en");
  const [vanId, setVanId] = useState("");
  const [approvalLimitRupees, setApprovalLimitRupees] = useState("");

  const [assignTech, setAssignTech] = useState<Record<string, string>>({});

  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!api.listUsers) return;
    let active = true;
    api
      .listUsers()
      .then((data) => {
        if (!active) return;
        setUsers(data.users);
        setWarehouses(data.warehouses);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load team");
      });
    return () => {
      active = false;
    };
  }, [api, reloadKey]);

  async function handleInvite(event: FormEvent) {
    event.preventDefault();
    if (!api.inviteUser) return;
    setInvited(null);
    try {
      const limitPaise =
        role === "manager" && approvalLimitRupees.trim()
          ? Math.round(Number(approvalLimitRupees) * 100)
          : null;
      const created = await api.inviteUser({
        name,
        email,
        role,
        language,
        van_warehouse_id: role === "technician" && vanId ? vanId : null,
        approval_limit_paise: limitPaise,
      });
      setName("");
      setEmail("");
      setApprovalLimitRupees("");
      setInvited({ name: created.name, email: email.trim(), role: created.role });
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not invite this person. Try again.");
    }
  }

  async function toggleStatus(u: UserAccount) {
    if (!api.updateUser) return;
    const nextStatus = u.status === "disabled" ? "active" : "disabled";
    try {
      await api.updateUser(u.id, { status: nextStatus });
      setNotice(
        nextStatus === "disabled"
          ? `${u.name} can no longer sign in.`
          : `${u.name} can sign in again.`,
      );
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change this person. Try again.");
    }
  }

  async function handleAssign(workOrderId: string, techId: string) {
    if (!api.assignWorkOrder || !techId) return;
    try {
      const res = await api.assignWorkOrder(workOrderId, techId);
      const tech = users.find((u) => u.id === res.assigned_to);
      setNotice(`${res.id} is now with ${tech ? tech.name : res.assigned_to}.`);
      onAssigned();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not assign this job. Try again.");
    }
  }

  async function copyInvite(email: string) {
    try {
      await navigator.clipboard?.writeText(inviteLink(email));
      setNotice(`Invite link for ${email} copied.`);
    } catch {
      setNotice(`Could not copy. The link is ${inviteLink(email)}`);
    }
  }

  if (!api.listUsers) return null;

  const vans = warehouses.filter((w) => w.kind === "van");
  const activeTechs = users.filter((u) => u.role === "technician" && u.status !== "disabled");
  const openJobs = jobs.filter((j) => j.status === "open");

  const columns: Column<UserAccount>[] = [
    {
      key: "name",
      header: "Name",
      title: true,
      cell: (u) => (
        <span className="person">
          <strong>{u.name}</strong>
          {u.email && <span className="email">{u.email}</span>}
        </span>
      ),
    },
    { key: "role", header: "Role", cell: (u) => ROLE_WORD[u.role] },
    {
      key: "status",
      header: "Status",
      cell: (u) => (
        <Chip tone={STATUS_TONE[u.status] ?? "neutral"}>{STATUS_WORD[u.status] ?? u.status}</Chip>
      ),
    },
    {
      key: "details",
      header: "Details",
      cell: (u) =>
        u.role === "technician"
          ? `${LANGUAGE_WORD[u.language] ?? u.language}${u.van_warehouse_id ? ` · ${u.van_warehouse_id}` : ""}`
          : u.role === "manager" && u.approval_limit_paise != null
            ? `Limit ${formatRupeesShort(u.approval_limit_paise)}`
            : "-",
    },
    {
      key: "actions",
      header: "Actions",
      actions: true,
      cell: (u) => (
        <>
          {u.status === "invited" && u.email && (
            <button type="button" className="sm" onClick={() => void copyInvite(u.email ?? "")}>
              Copy invite
            </button>
          )}
          <button
            type="button"
            className={u.status === "disabled" ? "sm" : "sm reject"}
            onClick={() => (u.status === "disabled" ? void toggleStatus(u) : setConfirmDisable(u))}
          >
            {u.status === "disabled" ? "Reactivate" : "Disable"}
          </button>
        </>
      ),
    },
  ];

  return (
    <section aria-labelledby="team-heading">
      <div className="team-layout">
        <div className="stack-lg">
          <section className="card">
            <div className="section-title">
              <h2 id="team-heading">Team</h2>
              <span className="muted tnum">{users.length} people</span>
            </div>
            {users.length === 0 ? (
              <EmptyState icon="users" title="No people yet">
                Invite the first person with the form.
              </EmptyState>
            ) : (
              <DataTable caption="People" columns={columns} rows={users} rowKey={(u) => u.id} />
            )}
          </section>
          {openJobs.length > 0 && activeTechs.length > 0 && (
            <section className="card" aria-labelledby="assign-heading">
              <h3 id="assign-heading">Jobs waiting for a technician</h3>
              <ul className="assign-list">
                {openJobs.map((j) => (
                  <li key={j.work_order_id} className="assign-row">
                    <span>
                      {j.work_order_id} · {j.client_name}
                    </span>
                    <select
                      aria-label={`Technician for ${j.work_order_id}`}
                      value={assignTech[j.work_order_id] ?? ""}
                      onChange={(e) =>
                        setAssignTech((old) => ({ ...old, [j.work_order_id]: e.target.value }))
                      }
                    >
                      <option value="">Choose technician</option>
                      {activeTechs.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.name}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      className="brand"
                      disabled={!assignTech[j.work_order_id]}
                      aria-label={`Assign ${j.work_order_id}`}
                      onClick={() =>
                        void handleAssign(j.work_order_id, assignTech[j.work_order_id] ?? "")
                      }
                    >
                      Assign
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>

        <div className="stack-lg invite-card">
          <form className="card stack" onSubmit={(e) => void handleInvite(e)}>
            <h3>Invite a person</h3>
            <div className="field-grid">
              <label className="field">
                Full name
                <input value={name} onChange={(e) => setName(e.target.value)} required />
              </label>
              <label className="field">
                Google email
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                Role
                <select value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
                  <option value="technician">Technician</option>
                  <option value="manager">Manager</option>
                  <option value="ops">Ops</option>
                </select>
              </label>
              <label className="field">
                Language
                <select value={language} onChange={(e) => setLanguage(e.target.value)}>
                  <option value="hi-en">Hinglish</option>
                  <option value="te-en">Telugu and English</option>
                  <option value="en">English</option>
                </select>
              </label>
              {role === "technician" && (
                <label className="field">
                  Van
                  <select value={vanId} onChange={(e) => setVanId(e.target.value)}>
                    <option value="">No van yet</option>
                    {vans.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {role === "manager" && (
                <label className="field">
                  Approval limit (rupees)
                  <input
                    type="number"
                    min="0"
                    value={approvalLimitRupees}
                    onChange={(e) => setApprovalLimitRupees(e.target.value)}
                  />
                </label>
              )}
            </div>
            <button type="submit" className="brand">
              Send invite
            </button>
          </form>

          {invited && (
            <div className="panel" role="status">
              <h3>Invite saved</h3>
              <p>
                {invited.name} can now sign in as {ROLE_WORD[invited.role]} with the Google account{" "}
                {invited.email}. Send them this link:
              </p>
              <p>
                <code>{inviteLink(invited.email)}</code>
              </p>
              <div className="actions">
                <button type="button" onClick={() => void copyInvite(invited.email)}>
                  Copy link
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {confirmDisable && (
        <Sheet
          title={`Disable ${confirmDisable.name}?`}
          closeLabel="Keep active"
          onClose={() => setConfirmDisable(null)}
        >
          <p>{confirmDisable.name} will not be able to sign in. You can turn this back on later.</p>
          <button
            type="button"
            className="stop"
            onClick={() => {
              const u = confirmDisable;
              setConfirmDisable(null);
              void toggleStatus(u);
            }}
          >
            Yes, disable
          </button>
        </Sheet>
      )}
      <ToastRegion toasts={toasts} onDismiss={dismiss} />
    </section>
  );
}
