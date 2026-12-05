import { useReducer, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { LANGUAGE_LABELS, LANGUAGES, asLang } from "../core/copy";
import type { UserAccount } from "../core/auth";
import { clockTime } from "../core/dashboard";
import { formatRupeesShort } from "../core/money";
import { useResource } from "../hooks";
import { useServices } from "../services";
import { Chip } from "./ui/Chip";
import { Skeleton } from "./ui/Skeleton";

const ROLE_LABEL = { technician: "Technician", manager: "Manager", ops: "Ops" } as const;

// What each role may and may not do. Fixed text: it shows segregation of duties to the person
// and to anyone looking over their shoulder.
const BOUNDARY = {
  technician: {
    can: "Speak a repair request, check stock, confirm the read-back.",
    cannot: "Approve a repair, see approvals or Operations.",
  },
  manager: {
    can: "Approve or reject repairs from your technicians.",
    cannot: "Act as a technician, post jobs or open Operations.",
  },
  ops: {
    can: "Invite people, post and assign jobs, watch the system.",
    cannot: "Approve repairs, see a manager's decisions, act as a technician.",
  },
} as const;

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (
    (parts[0]?.[0] ?? "") + (parts.length > 1 ? (parts.at(-1)?.[0] ?? "") : "")
  ).toUpperCase();
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="profile-row">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

const NOT_SET = <span className="muted">Not set</span>;

// The signed-in person's own account, from GET /v1/auth/me. Language and phone can be changed
// (POST /v1/me/preferences); everything else is set by Ops and shown as it is.
export function Profile({
  user,
  onUserUpdated,
}: {
  user: UserAccount;
  onUserUpdated(user: UserAccount): void;
}) {
  const api = useServices()?.api;
  const navigate = useNavigate();
  const [refresh, reload] = useReducer((n: number) => n + 1, 0);
  const me = useResource<UserAccount>(
    api?.getMe ? `me:${user.id}` : null,
    () => api!.getMe!(),
    refresh,
  );
  // The sign-in reply has the basics; /auth/me adds names and the team.
  const account = { ...user, ...(me.data ?? {}) };
  const [language, setLanguage] = useState<string | null>(null);
  const [phone, setPhone] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const chosenLanguage = language ?? asLang(account.language);
  const typedPhone = phone ?? account.phone ?? "";
  const changedLanguage = language !== null && language !== asLang(account.language);
  const changedPhone =
    phone !== null && phone.trim() !== (account.phone ?? "") && phone.trim() !== "";
  const boundary = BOUNDARY[account.role];

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!api?.updatePreferences || saving || (!changedLanguage && !changedPhone)) return;
    setSaving(true);
    setMessage(null);
    try {
      const updated = await api.updatePreferences({
        ...(changedLanguage ? { language: chosenLanguage } : {}),
        ...(changedPhone ? { phone: phone!.trim() } : {}),
      });
      onUserUpdated({ ...user, ...updated });
      setLanguage(null);
      setPhone(null);
      reload();
      setMessage({ text: "Saved.", error: false });
    } catch (cause) {
      setMessage({
        text: cause instanceof Error ? cause.message : "Could not save. Try again.",
        error: true,
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="profile-page">
      <div className="page-head">
        <button type="button" className="secondary" onClick={() => navigate(-1)}>
          Back
        </button>
      </div>
      <section className="card profile-card" aria-labelledby="profile-heading">
        <header className="profile-head">
          <span className="avatar profile-avatar" aria-hidden="true">
            {initials(account.name)}
          </span>
          <div>
            <h1 id="profile-heading">{account.name}</h1>
            <p className="head-chips">
              <Chip tone="info">{ROLE_LABEL[account.role]}</Chip>
              <Chip tone={account.status === "active" ? "ok" : "warn"}>
                {account.status === "active"
                  ? "Active"
                  : account.status === "invited"
                    ? "Invited"
                    : "Disabled"}
              </Chip>
            </p>
          </div>
        </header>
        {!me.data && !me.error && api?.getMe && <Skeleton lines={3} />}
        {me.error && (
          <div className="skeleton-failed" role="alert">
            <p>Some details could not be loaded. What is shown comes from your sign-in.</p>
            <button type="button" onClick={reload}>
              Try again
            </button>
          </div>
        )}
        <dl className="profile-list">
          <Row label="Email">{account.email ?? NOT_SET}</Row>
          <Row label="Phone">{account.phone ?? NOT_SET}</Row>
          {account.employee_code && <Row label="Employee code">{account.employee_code}</Row>}
          {account.role === "technician" && (
            <>
              <Row label="Territory">{account.territory ?? NOT_SET}</Row>
              <Row label="Manager">{account.manager_name ?? account.manager_id ?? NOT_SET}</Row>
              <Row label="Van">
                {account.van_warehouse_name ?? account.van_warehouse_id ?? NOT_SET}
              </Row>
              <Row label="Depot">
                {account.depot_warehouse_name ?? account.depot_warehouse_id ?? NOT_SET}
              </Row>
              <Row label="Limit per visit">
                {account.default_tech_cap_paise === null
                  ? NOT_SET
                  : formatRupeesShort(account.default_tech_cap_paise)}
              </Row>
            </>
          )}
          {account.role === "manager" && (
            <>
              <Row label="Region">{account.region ?? NOT_SET}</Row>
              <Row label="Approval limit">
                {account.approval_limit_paise === null
                  ? "No limit set"
                  : formatRupeesShort(account.approval_limit_paise)}
              </Row>
              <Row label="Team">
                {account.team && account.team.length > 0
                  ? account.team.map((member) => member.name).join(", ")
                  : "No technicians are mapped to you yet"}
              </Row>
            </>
          )}
          <Row label="Language">{LANGUAGE_LABELS[asLang(account.language)]}</Row>
          <Row label="Last sign-in">{clockTime(account.last_login_at)}</Row>
          <Row label="Can do">{boundary.can}</Row>
          <Row label="Cannot do">{boundary.cannot}</Row>
        </dl>
      </section>

      {api?.updatePreferences && (
        <form className="card profile-edit stack" onSubmit={(event) => void save(event)}>
          <h2>Change language or phone</h2>
          <label className="note">
            Language
            <select value={chosenLanguage} onChange={(event) => setLanguage(event.target.value)}>
              {LANGUAGES.map((id) => (
                <option key={id} value={id}>
                  {LANGUAGE_LABELS[id]}
                </option>
              ))}
            </select>
          </label>
          <label className="note">
            Phone
            <input
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              value={typedPhone}
              onChange={(event) => setPhone(event.target.value)}
            />
          </label>
          <p className="muted">Everything else on this page is set by your Ops team.</p>
          {message && (
            <p
              role={message.error ? "alert" : "status"}
              className={message.error ? "error" : undefined}
            >
              {message.text}
            </p>
          )}
          <button
            type="submit"
            className="primary"
            disabled={saving || (!changedLanguage && !changedPhone)}
          >
            {saving ? "Saving…" : "Save"}
          </button>
        </form>
      )}
    </main>
  );
}
