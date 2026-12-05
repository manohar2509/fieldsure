import { useEffect, useMemo, useState, type FormEvent } from "react";
import { ApiError, type Api } from "../../core/api";
import type { UserAccount, UserRole, WarehouseSummary } from "../../core/auth";
import { LANGUAGE_LABELS } from "../../core/copy";
import { clockTime, type OpsDashboard } from "../../core/dashboard";
import { formatRupeesShort } from "../../core/money";
import { LoadState } from "../dash/LoadState";
import { Chip, type Tone } from "../ui/Chip";
import { DataTable, type Column } from "../ui/DataTable";
import { EmptyState } from "../ui/EmptyState";
import { Sheet } from "../ui/Sheet";
import { ToastRegion, useToasts } from "../ui/Toasts";

const ROLE_WORD: Record<UserRole, string> = {
  technician: "Technician",
  manager: "Manager",
  ops: "Ops",
};

const LANGUAGE_WORD: Record<string, string> = LANGUAGE_LABELS;

const STATUS_TONE: Record<string, Tone> = { active: "ok", invited: "info", disabled: "stop" };
const STATUS_WORD: Record<string, string> = {
  active: "Active",
  invited: "Invited",
  disabled: "Disabled",
};

type RoleFilter = "all" | "manager" | "technician" | "ops" | "invited";
const ROLE_FILTERS: { id: RoleFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "manager", label: "Managers" },
  { id: "technician", label: "Technicians" },
  { id: "ops", label: "Ops" },
  { id: "invited", label: "Invited" },
];

export function emailOutcome(status: string | undefined): string {
  if (status === "accepted")
    return "Email accepted by the mail server. Inbox delivery is not confirmed.";
  if (status === "disabled")
    return "Email is not configured. Share the sign-in link or ask the administrator to configure email.";
  if (status === "failed") return "Email could not be sent. Share the link or retry sending.";
  return "Email delivery status is unknown. Check with the recipient before retrying; another email may be sent.";
}

export function inviteLink(email: string): string {
  return `${window.location.origin}/login?email=${encodeURIComponent(email)}`;
}

export function PeopleTab({
  api,
  health,
}: {
  api: Api;
  health: OpsDashboard["team_health"] | null;
}) {
  const [users, setUsers] = useState<UserAccount[]>([]);
  const [warehouses, setWarehouses] = useState<WarehouseSummary[]>([]);
  const { toasts, push, dismiss } = useToasts();
  const [sending, setSending] = useState(false);
  const [resending, setResending] = useState<string | null>(null);
  const [showInvite, setShowInvite] = useState(false);
  const [invited, setInvited] = useState<{
    id: string;
    name: string;
    email: string;
    role: UserRole;
    emailStatus?: string;
  } | null>(null);
  const [confirmDisable, setConfirmDisable] = useState<UserAccount | null>(null);

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<UserRole>("technician");
  const [language, setLanguage] = useState("hi-en");
  const [managerId, setManagerId] = useState("");
  const [vanId, setVanId] = useState("");
  const [approvalLimitRupees, setApprovalLimitRupees] = useState("");
  const [roleFilter, setRoleFilter] = useState<RoleFilter>("all");
  const [text, setText] = useState("");
  const [view, setView] = useState<"list" | "managers">("list");

  const [reloadKey, setReloadKey] = useState(0);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "failed">("loading");

  useEffect(() => {
    if (!api.listUsers) return;
    let active = true;
    api
      .listUsers()
      .then((data) => {
        if (!active) return;
        setUsers(data.users);
        setWarehouses(data.warehouses);
        setLoadState("ready");
      })
      .catch((err) => {
        if (!active) return;
        setLoadState((old) => (old === "ready" ? old : "failed"));
        push(err instanceof Error ? err.message : "Failed to load people", true);
      });
    return () => {
      active = false;
    };
  }, [api, reloadKey, push]);

  const vans = warehouses.filter((w) => w.kind === "van");
  const vanName = (id: string | null | undefined) =>
    id ? (warehouses.find((w) => w.id === id)?.name ?? id) : null;
  const managers = users.filter((u) => u.role === "manager" && u.status !== "disabled");
  const managerById = useMemo(
    () => new Map(users.filter((u) => u.role === "manager").map((m) => [m.id, m])),
    [users],
  );
  const needle = text.trim().toLowerCase();
  const filteredUsers = users.filter((u) => {
    if (
      roleFilter === "invited"
        ? u.status !== "invited"
        : roleFilter !== "all" && u.role !== roleFilter
    )
      return false;
    return !needle || `${u.name} ${u.email ?? ""}`.toLowerCase().includes(needle);
  });

  async function handleInvite(event: FormEvent) {
    event.preventDefault();
    if (!api.inviteUser || sending) return;
    setSending(true);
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
        manager_id: role === "technician" && managerId ? managerId : null,
        van_warehouse_id: role === "technician" && vanId ? vanId : null,
        approval_limit_paise: limitPaise,
      });
      setName("");
      setEmail("");
      setManagerId("");
      setApprovalLimitRupees("");
      setInvited({
        id: created.id,
        name: created.name,
        email: email.trim(),
        role: created.role,
        emailStatus:
          created.invite_email_status ?? (created.invite_email_sent ? "accepted" : "unknown"),
      });
      setReloadKey((k) => k + 1);
    } catch (err) {
      // A lost HTTP response can hide a committed account. Recover the list before
      // suggesting that Ops provision the same person again.
      const message = err instanceof Error ? err.message : "Could not confirm the invite result";
      push(`${message}. Check People before creating another invite.`, true);
      setReloadKey((k) => k + 1);
    } finally {
      setSending(false);
    }
  }

  async function resend(userId: string) {
    if (!api.resendInvite || resending) return;
    setResending(userId);
    try {
      const result = await api.resendInvite(userId);
      push(emailOutcome(result.invite_email_status), result.invite_email_status !== "accepted");
      setInvited((previous) =>
        previous?.id === userId
          ? { ...previous, emailStatus: result.invite_email_status }
          : previous,
      );
    } catch (error) {
      push(
        error instanceof ApiError && error.status === 429
          ? "Please wait before resending this invitation. You can share the sign-in link now."
          : "Could not resend. Check with the recipient before retrying, or share the sign-in link.",
        true,
      );
    } finally {
      setResending(null);
    }
  }

  async function toggleStatus(u: UserAccount) {
    if (!api.updateUser) return;
    const nextStatus = u.status === "disabled" ? "active" : "disabled";
    try {
      await api.updateUser(u.id, { status: nextStatus });
      push(
        nextStatus === "disabled"
          ? `${u.name} can no longer sign in.`
          : `${u.name} can sign in again.`,
      );
      setReloadKey((k) => k + 1);
    } catch (err) {
      push(err instanceof Error ? err.message : "Could not change this person. Try again.", true);
    }
  }

  async function updateTechManager(tech: UserAccount, nextManagerId: string) {
    if (!api.updateUser) return;
    try {
      await api.updateUser(tech.id, { manager_id: nextManagerId || null });
      push(`Updated the manager for ${tech.name}.`);
      setReloadKey((k) => k + 1);
    } catch (err) {
      push(err instanceof Error ? err.message : "Could not update the manager.", true);
    }
  }

  async function copyInvite(address: string) {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(inviteLink(address));
      push(`Invite link for ${address} copied.`);
    } catch {
      push(`Could not copy. The link is ${inviteLink(address)}`);
    }
  }

  if (!api.listUsers) return null;

  const teamOf = (u: UserAccount) => {
    if (u.role === "technician") {
      const mgr = u.manager_id ? managerById.get(u.manager_id) : undefined;
      return mgr ? `Reports to ${mgr.name}` : "No manager";
    }
    if (u.role === "manager") {
      const count = users.filter((t) => t.role === "technician" && t.manager_id === u.id).length;
      const limit =
        u.approval_limit_paise != null
          ? `Limit ${formatRupeesShort(u.approval_limit_paise)}`
          : "No limit set";
      return `${limit} · ${count} ${count === 1 ? "technician" : "technicians"}`;
    }
    return "-";
  };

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
    { key: "language", header: "Language", cell: (u) => LANGUAGE_WORD[u.language] ?? u.language },
    { key: "team", header: "Team", cell: teamOf },
    {
      key: "van",
      header: "Van",
      cell: (u) => (u.role === "technician" ? (vanName(u.van_warehouse_id) ?? "No van") : "-"),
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
          {u.status === "invited" && u.email && api.resendInvite && (
            <button
              type="button"
              className="sm"
              disabled={resending !== null}
              onClick={() => void resend(u.id)}
            >
              {resending === u.id ? "Sending…" : "Resend email"}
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
    <div className="stack-lg">
      <div className="section-title">
        <p className="muted">
          {health
            ? `${health.active} active, ${health.invited} invited, ${health.disabled} disabled. ${health.signed_in_7d} signed in during the last 7 days, ${health.never_signed_in} never signed in. Last sign-in ${clockTime(health.last_sign_in_at)}.`
            : "Who can sign in, and who reports to whom."}
        </p>
        {api.inviteUser && (
          <button
            type="button"
            className="brand primary"
            onClick={() => {
              setInvited(null);
              setShowInvite(true);
            }}
          >
            Invite person
          </button>
        )}
      </div>
      <section className="card" aria-label="People">
        <div className="ops-toolbar">
          <div className="filter-chips" role="group" aria-label="Show">
            {ROLE_FILTERS.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={roleFilter === item.id}
                className={`chip-button${roleFilter === item.id ? " on" : ""}`}
                onClick={() => setRoleFilter(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="ops-filters">
            <input
              type="search"
              aria-label="Search people"
              placeholder="Search name or email"
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            <div className="filter-chips" role="group" aria-label="View">
              {(
                [
                  ["list", "List"],
                  ["managers", "By manager"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={view === id}
                  className={`chip-button${view === id ? " on" : ""}`}
                  onClick={() => setView(id)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>
        {loadState !== "ready" ? (
          <LoadState
            state={loadState}
            what="The people list"
            onRetry={() => {
              setLoadState("loading");
              setReloadKey((k) => k + 1);
            }}
          />
        ) : view === "managers" ? (
          <ReportingTeams
            users={users}
            managers={managers}
            vanName={vanName}
            onChange={(tech, manager) => void updateTechManager(tech, manager)}
          />
        ) : filteredUsers.length === 0 ? (
          <EmptyState icon="users" title="No people in this view">
            Try another filter or invite a new person.
          </EmptyState>
        ) : (
          <>
            <p className="muted tnum">
              {filteredUsers.length} of {users.length}
            </p>
            <DataTable
              caption="People"
              columns={columns}
              rows={filteredUsers}
              rowKey={(u) => u.id}
            />
          </>
        )}
      </section>

      {showInvite && (
        <Sheet
          title="Invite a person"
          closeLabel="Close"
          onClose={() => {
            setShowInvite(false);
            setInvited(null);
          }}
        >
          {invited ? (
            <div className="stack" role="status">
              <h3>Account created</h3>
              <p>{emailOutcome(invited.emailStatus)}</p>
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
                {api.resendInvite && (
                  <button
                    type="button"
                    disabled={resending !== null}
                    onClick={() => void resend(invited.id)}
                  >
                    {resending === invited.id ? "Sending…" : "Resend email"}
                  </button>
                )}
                <button type="button" onClick={() => setInvited(null)}>
                  Invite another
                </button>
              </div>
            </div>
          ) : (
            <form className="stack" onSubmit={(e) => void handleInvite(e)}>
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
                    <option value="hi-en">{LANGUAGE_LABELS["hi-en"]}</option>
                    <option value="te-en">{LANGUAGE_LABELS["te-en"]}</option>
                    <option value="en">English</option>
                  </select>
                </label>
                {role === "technician" && (
                  <>
                    <label className="field">
                      Reporting manager
                      <select value={managerId} onChange={(e) => setManagerId(e.target.value)}>
                        <option value="">Any manager (no fixed manager)</option>
                        {managers.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.name}
                          </option>
                        ))}
                      </select>
                    </label>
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
                  </>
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
              <button type="submit" className="brand primary" disabled={sending}>
                {sending ? "Creating account…" : "Send invite"}
              </button>
            </form>
          )}
        </Sheet>
      )}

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
    </div>
  );
}

function ReportingTeams({
  users,
  managers,
  vanName,
  onChange,
}: {
  users: UserAccount[];
  managers: UserAccount[];
  vanName(id: string | null | undefined): string | null;
  onChange(tech: UserAccount, managerId: string): void;
}) {
  if (managers.length === 0) {
    return (
      <EmptyState icon="users" title="There are no managers yet">
        Invite a manager first, then assign technicians to them.
      </EmptyState>
    );
  }
  const unassigned = users.filter(
    (u) => u.role === "technician" && !managers.some((m) => m.id === u.manager_id),
  );
  const groups = [
    ...managers.map((mgr) => ({
      key: mgr.id,
      title: mgr.name,
      sub:
        mgr.approval_limit_paise != null
          ? `Limit ${formatRupeesShort(mgr.approval_limit_paise)}`
          : "No approval limit",
      reports: users.filter((u) => u.role === "technician" && u.manager_id === mgr.id),
    })),
    ...(unassigned.length > 0
      ? [{ key: "none", title: "No manager yet", sub: "", reports: unassigned }]
      : []),
  ];
  return (
    <div className="stack-md">
      {groups.map((group) => (
        <section key={group.key} className="panel" aria-label={group.title}>
          <div className="section-title">
            <h3>{group.title}</h3>
            <span className="muted">
              {group.sub && `${group.sub} · `}
              {group.reports.length} {group.reports.length === 1 ? "technician" : "technicians"}
            </span>
          </div>
          {group.reports.length === 0 ? (
            <p className="muted">No technicians report to this manager yet.</p>
          ) : (
            <ul className="assign-list">
              {group.reports.map((tech) => (
                <li key={tech.id} className="assign-row">
                  <span>
                    {tech.name}
                    <small className="muted"> · {vanName(tech.van_warehouse_id) ?? "No van"}</small>
                  </span>
                  <select
                    aria-label={`Manager for ${tech.name}`}
                    value={tech.manager_id ?? ""}
                    onChange={(e) => onChange(tech, e.target.value)}
                  >
                    <option value="">No manager</option>
                    {managers.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                  </select>
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}
