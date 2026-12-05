import { useReducer, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useCopy, useLang } from "../copy";
import {
  asLang,
  hasScriptChoice,
  LANGUAGE_LABELS,
  LANGUAGES,
  langAttr,
  type Lang,
  type Script,
} from "../core/copy";
import type { UserAccount } from "../core/auth";
import { clockTime } from "../core/dashboard";
import { formatRupeesShort } from "../core/money";
import { setPrefs, usePrefs } from "../core/prefs";
import { useResource } from "../hooks";
import { useServices } from "../services";
import { Chip } from "./ui/Chip";
import { Skeleton } from "./ui/Skeleton";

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

// One choice from a short list, as a large tap target that names itself in its own script.
function ChoiceCards<T extends string>({
  name,
  legend,
  value,
  options,
  onChange,
  disabled,
}: {
  name: string;
  legend: string;
  value: T;
  options: { id: T; label: string; lang: string }[];
  onChange(value: T): void;
  disabled?: boolean;
}) {
  return (
    <fieldset className="choice-cards">
      <legend>{legend}</legend>
      <div className="choice-card-row">
        {options.map((option) => (
          <label key={option.id} className={`choice-card${value === option.id ? " on" : ""}`}>
            <input
              type="radio"
              name={name}
              value={option.id}
              checked={value === option.id}
              disabled={disabled}
              onChange={() => onChange(option.id)}
            />
            <span lang={option.lang}>{option.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

// The signed-in person's own account, from GET /v1/auth/me. Language and phone can be changed
// (POST /v1/me/preferences); everything else is set by Ops and shown as it is. The short part
// comes first: who I am, the language, the phone. The rest is folded under "My details".
export function Profile({
  user,
  onUserUpdated,
}: {
  user: UserAccount;
  onUserUpdated(user: UserAccount): void;
}) {
  const api = useServices()?.api;
  const navigate = useNavigate();
  const copy = useCopy();
  const text = copy.profilePage;
  const lang = useLang();
  const prefs = usePrefs();
  const [refresh, reload] = useReducer((n: number) => n + 1, 0);
  const me = useResource<UserAccount>(
    api?.getMe ? `me:${user.id}` : null,
    () => api!.getMe!(),
    refresh,
  );
  // The sign-in reply has the basics; /auth/me adds names and the team.
  const account = { ...user, ...(me.data ?? {}) };
  const [language, setLanguage] = useState<Lang | null>(null);
  const [phone, setPhone] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const savedLanguage = asLang(account.language);
  const chosenLanguage = language ?? savedLanguage;
  const typedPhone = phone ?? account.phone ?? "";
  const changedLanguage = language !== null && language !== savedLanguage;
  const changedPhone =
    phone !== null && phone.trim() !== (account.phone ?? "") && phone.trim() !== "";
  const notSet = <span className="muted">{text.notSet}</span>;
  // The script setting belongs to the technician screens, the only ones that have native script.
  const showScript = account.role === "technician" && hasScriptChoice(lang);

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
      setMessage({ text: text.saved, error: false });
    } catch (cause) {
      setMessage({
        text: cause instanceof Error ? cause.message : text.saveFailed,
        error: true,
      });
    } finally {
      setSaving(false);
    }
  }

  const status =
    account.status === "active"
      ? text.status.active
      : account.status === "invited"
        ? text.status.invited
        : text.status.disabled;

  return (
    <main className="profile-page">
      <div className="page-head">
        <button type="button" className="secondary" onClick={() => navigate(-1)}>
          {text.back}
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
              <Chip tone="info">{text.roles[account.role]}</Chip>
              <Chip tone={account.status === "active" ? "ok" : "warn"}>{status}</Chip>
            </p>
          </div>
        </header>
      </section>

      {api?.updatePreferences && (
        <form className="card profile-edit stack" onSubmit={(event) => void save(event)}>
          <ChoiceCards<Lang>
            name="language"
            legend={text.languageCard}
            value={chosenLanguage}
            options={LANGUAGES.map((id) => ({
              id,
              label: LANGUAGE_LABELS[id],
              lang: id === "en" ? "en" : id === "hi-en" ? "hi" : "te",
            }))}
            onChange={setLanguage}
            disabled={saving}
          />
          {changedLanguage && <p className="muted">{copy.languageRenew}</p>}
          {showScript && (
            <ChoiceCards<Script>
              name="script"
              legend={copy.scriptTitle}
              value={prefs.script}
              options={[
                { id: "native", label: copy.scriptNative, lang: langAttr(lang, "native") },
                { id: "roman", label: copy.scriptRoman, lang: langAttr(lang, "roman") },
              ]}
              onChange={(script) => setPrefs({ script })}
            />
          )}
          {showScript && <p className="muted">{copy.scriptNote}</p>}
          <label className="note">
            {text.phoneField}
            <input
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              value={typedPhone}
              onChange={(event) => setPhone(event.target.value)}
            />
          </label>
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
            className="brand primary"
            disabled={saving || (!changedLanguage && !changedPhone)}
          >
            {saving ? text.saving : text.save}
          </button>
        </form>
      )}

      <details className="card profile-details">
        <summary>{text.myDetails}</summary>
        {!me.data && !me.error && api?.getMe && <Skeleton lines={3} />}
        {me.error && (
          <div className="skeleton-failed" role="alert">
            <p>{text.partial}</p>
            <button type="button" onClick={reload}>
              {text.tryAgain}
            </button>
          </div>
        )}
        <dl className="profile-list">
          <Row label={text.email}>{account.email ?? notSet}</Row>
          <Row label={text.phone}>{account.phone ?? notSet}</Row>
          {account.employee_code && <Row label={text.employeeCode}>{account.employee_code}</Row>}
          {account.role === "technician" && (
            <>
              <Row label={text.territory}>{account.territory ?? notSet}</Row>
              <Row label={text.manager}>{account.manager_name ?? account.manager_id ?? notSet}</Row>
              <Row label={text.van}>
                {account.van_warehouse_name ?? account.van_warehouse_id ?? notSet}
              </Row>
              <Row label={text.depot}>
                {account.depot_warehouse_name ?? account.depot_warehouse_id ?? notSet}
              </Row>
              <Row label={text.limitPerVisit}>
                {account.default_tech_cap_paise === null
                  ? notSet
                  : formatRupeesShort(account.default_tech_cap_paise)}
              </Row>
            </>
          )}
          {account.role === "manager" && (
            <>
              <Row label={text.region}>{account.region ?? notSet}</Row>
              <Row label={text.approvalLimit}>
                {account.approval_limit_paise === null
                  ? text.noLimit
                  : formatRupeesShort(account.approval_limit_paise)}
              </Row>
              <Row label={text.team}>
                {account.team && account.team.length > 0
                  ? account.team.map((member) => member.name).join(", ")
                  : text.noTeam}
              </Row>
            </>
          )}
          <Row label={text.lastSignIn}>{clockTime(account.last_login_at)}</Row>
          <Row label={text.canTitle}>{text.can[account.role]}</Row>
          <Row label={text.cannotTitle}>{text.cannot[account.role]}</Row>
        </dl>
        <p className="muted">{text.ownedByOps}</p>
      </details>
    </main>
  );
}
