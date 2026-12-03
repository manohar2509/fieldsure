import { useEffect, useState, type FormEvent } from "react";
import type { Api, JobSummary } from "../core/api";
import type { UserAccount, UserRole, WarehouseSummary } from "../core/auth";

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
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<UserRole>("technician");
  const [language, setLanguage] = useState("hi-en");
  const [vanId, setVanId] = useState("");
  const [approvalLimitRupees, setApprovalLimitRupees] = useState("");

  const [assignWoId, setAssignWoId] = useState("");
  const [assignTechId, setAssignTechId] = useState("");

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
    setError(null);
    setNotice(null);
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
      setNotice(`Invited ${created.name} (${created.id}) as ${created.role}`);
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to invite user");
    }
  }

  async function toggleStatus(u: UserAccount) {
    if (!api.updateUser) return;
    setError(null);
    setNotice(null);
    const nextStatus = u.status === "disabled" ? "active" : "disabled";
    try {
      await api.updateUser(u.id, { status: nextStatus });
      setNotice(`${u.name} (${u.id}) marked ${nextStatus}`);
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user");
    }
  }

  async function handleAssign(event: FormEvent) {
    event.preventDefault();
    if (!api.assignWorkOrder || !assignWoId || !assignTechId) return;
    setError(null);
    setNotice(null);
    try {
      const res = await api.assignWorkOrder(assignWoId, assignTechId);
      setNotice(`Assigned ${res.id} to ${res.assigned_to}`);
      onAssigned();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to assign work order");
    }
  }

  if (!api.listUsers) return null;

  const vans = warehouses.filter((w) => w.kind === "van");
  const activeTechs = users.filter((u) => u.role === "technician" && u.status !== "disabled");
  const openJobs = jobs.filter((j) => j.status === "open");

  return (
    <section className="card" aria-labelledby="team-heading">
      <h2 id="team-heading">Team & onboarding</h2>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="muted" role="status">
          {notice}
        </p>
      )}

      <form className="invite-form" onSubmit={(e) => void handleInvite(e)}>
        <h3>Invite member</h3>
        <div className="action-row">
          <input
            placeholder="Full name"
            aria-label="Invite name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
          <input
            type="email"
            placeholder="Google email"
            aria-label="Invite email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
          <select
            aria-label="Invite role"
            value={role}
            onChange={(e) => setRole(e.target.value as UserRole)}
          >
            <option value="technician">Technician</option>
            <option value="manager">Manager</option>
            <option value="ops">Ops</option>
          </select>
          <select
            aria-label="Invite language"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
          >
            <option value="hi-en">Hinglish (hi-en)</option>
            <option value="te-en">Telugu-English (te-en)</option>
            <option value="en">English (en)</option>
          </select>
          {role === "technician" && (
            <select
              aria-label="Invite van"
              value={vanId}
              onChange={(e) => setVanId(e.target.value)}
            >
              <option value="">No assigned van</option>
              {vans.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} ({v.id})
                </option>
              ))}
            </select>
          )}
          {role === "manager" && (
            <input
              type="number"
              min="0"
              placeholder="Approval limit (Rs)"
              aria-label="Manager approval limit"
              value={approvalLimitRupees}
              onChange={(e) => setApprovalLimitRupees(e.target.value)}
            />
          )}
          <button type="submit">Invite</button>
        </div>
      </form>

      {openJobs.length > 0 && activeTechs.length > 0 && (
        <form className="assign-form" onSubmit={(e) => void handleAssign(e)}>
          <h3>Assign open work order</h3>
          <div className="action-row">
            <select
              aria-label="Work order to assign"
              value={assignWoId}
              onChange={(e) => setAssignWoId(e.target.value)}
              required
            >
              <option value="">Select work order</option>
              {openJobs.map((j) => (
                <option key={j.work_order_id} value={j.work_order_id}>
                  {j.work_order_id} · {j.client_name}
                </option>
              ))}
            </select>
            <select
              aria-label="Technician to assign"
              value={assignTechId}
              onChange={(e) => setAssignTechId(e.target.value)}
              required
            >
              <option value="">Select technician</option>
              {activeTechs.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.id})
                </option>
              ))}
            </select>
            <button type="submit">Assign</button>
          </div>
        </form>
      )}

      <table className="users-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Name</th>
            <th>Email</th>
            <th>Role</th>
            <th>Status</th>
            <th>Profile</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id}>
              <td>{u.id}</td>
              <td>{u.name}</td>
              <td>{u.email ?? "-"}</td>
              <td>{u.role}</td>
              <td>{u.status}</td>
              <td>
                {u.role === "technician"
                  ? `${u.language}${u.van_warehouse_id ? ` · ${u.van_warehouse_id}` : ""}`
                  : u.role === "manager" && u.approval_limit_paise != null
                    ? `Limit Rs ${Math.round(u.approval_limit_paise / 100)}`
                    : "-"}
              </td>
              <td>
                {u.status === "invited" && u.email && (
                  <button
                    type="button"
                    onClick={() => {
                      const link = `${window.location.origin}/login?email=${encodeURIComponent(u.email ?? "")}`;
                      void navigator.clipboard?.writeText(link);
                      setNotice(`Copied invite link for ${u.email}`);
                    }}
                  >
                    Copy invite
                  </button>
                )}
                <button type="button" onClick={() => void toggleStatus(u)}>
                  {u.status === "disabled" ? "Reactivate" : "Disable"}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
