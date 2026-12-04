import { useEffect, useReducer, useRef, useState } from "react";
import { ActionTimeline } from "../components/ActionTimeline";
import { CapBar } from "../components/CapBar";
import { Chip } from "../components/ui/Chip";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { CopyProvider, useCopy } from "../copy";
import type { ApprovalItem } from "../core/api";
import { ApiError } from "../core/api";
import type { UserAccount } from "../core/auth";
import type { Copy } from "../core/copy";
import { shortHash } from "../core/draftModel";
import { formatRupeesShort } from "../core/money";
import { managerReason } from "../core/reasons";
import { formatQty } from "../core/units";
import { useCuePlayer, useDocumentTitle, useReloadTick, useResource, useWakeLock } from "../hooks";
import { useServices } from "../services";

const identity = (item: ApprovalItem) => `${item.draft_id}:${item.version}:${item.canonical_hash}`;

export function Manager({ user }: { user?: UserAccount } = {}) {
  return (
    <CopyProvider language={user?.language ?? "en"}>
      <ManagerScreen />
    </CopyProvider>
  );
}

function minutesSince(iso: string, now: number): number {
  const at = Date.parse(iso);
  return Number.isFinite(at) ? Math.max(0, Math.floor((now - at) / 60000)) : 0;
}

function ManagerScreen() {
  const services = useServices();
  const copy = useCopy();
  const { tick, status } = useReloadTick();
  const [refresh, reload] = useReducer((n: number) => n + 1, 0);
  const approvals = useResource(
    services ? "approvals" : null,
    () => services!.api.listApprovals(),
    tick + refresh,
  );
  const [selected, setSelected] = useState<ApprovalItem | null>(null);
  const [decidedIds, setDecidedIds] = useState<string[]>([]);
  const items = approvals.data?.items ?? [];
  // The oldest waiting request opens by itself and stays open, even after the technician replaces
  // it, so the card can say so. A request that was decided gives way once another is waiting.
  if (!selected && items[0]) setSelected(items[0]);
  const selectedStillPending =
    !!selected && items.some((candidate) => identity(candidate) === identity(selected));
  const selectedDecided = !!selected && decidedIds.includes(identity(selected));
  const item =
    selected && (selectedStillPending || !selectedDecided || !items[0])
      ? selected
      : (items[0] ?? null);
  const current = item && items.find((candidate) => identity(candidate) === identity(item));
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);

  // A new request makes a sound and a vibration once, shows in the page title, and keeps the
  // screen awake while this page is open.
  useWakeLock(true);
  useDocumentTitle(items.length > 0 ? copy.mgrArrivalTitle(items.length) : copy.appName);
  const cues = useCuePlayer();
  const seen = useRef<Set<string> | null>(null);
  const loaded = approvals.data;
  useEffect(() => {
    if (!loaded) return;
    const ids = loaded.items.map(identity);
    if (seen.current === null) {
      seen.current = new Set(ids);
      return;
    }
    const known = seen.current;
    const fresh = ids.some((id) => !known.has(id));
    ids.forEach((id) => known.add(id));
    if (fresh) cues.play("arrival");
  }, [loaded, cues]);

  const replacement = item
    ? items.find((other) => other.draft_id === item.draft_id && identity(other) !== identity(item))
    : undefined;
  const cancellations = approvals.data?.cancellations ?? [];

  return (
    <main className="manager">
      <section className={`manager-queue ${items.length <= 1 ? "single" : ""}`}>
        <div className="stack">
          <h2 aria-live="polite">{copy.mgrTitle(items.length)}</h2>
          <p className="muted">{copy.mgrHelp}</p>
        </div>
        {status !== "open" && (
          <p className="banner banner-stop" role="status">
            {copy.mgrNoConnection}
          </p>
        )}
        {approvals.error && (
          <p className="error" role="alert">
            {approvals.error}
          </p>
        )}
        {!approvals.data && !approvals.error && <Skeleton lines={3} />}
        {items.length === 0 && approvals.data && !approvals.error && (
          <EmptyState icon="check" title={copy.mgrNone} />
        )}
        {items.length > 0 && (
          <ul className="queue">
            {items.map((request) => (
              <li key={identity(request)}>
                <button
                  type="button"
                  className="queue-item"
                  aria-current={item && identity(item) === identity(request) ? "true" : undefined}
                  onClick={() => setSelected(request)}
                >
                  <strong>
                    {request.work_order_id} · {request.client_name}
                  </strong>
                  <span>
                    {formatRupeesShort(request.total_paise)} ·{" "}
                    {copy.mgrWaitingFor(minutesSince(request.requested_at, now))}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {cancellations.length > 0 && (
          <details className="manager-fyi" aria-labelledby="cancellation-fyi-heading">
            <summary id="cancellation-fyi-heading">{copy.mgrFyi(cancellations.length)}</summary>
            {cancellations.map((update) => (
              <article className="card stack" key={update.operation_id}>
                <p>
                  <strong>{update.client_name}</strong> · {update.serial_no}
                </p>
                <p>
                  {copy.mgrFyiLine(
                    update.work_order_id,
                    formatRupeesShort(update.released_paise),
                    formatRupeesShort(update.remaining_total_paise),
                  )}
                </p>
                <p className="muted">
                  {copy.mgrFyiNote} · <code>{update.operation_id}</code>
                </p>
              </article>
            ))}
          </details>
        )}
      </section>
      <section className="manager-card">
        {item && (
          <ApprovalCard
            key={identity(item)}
            item={item}
            copy={copy}
            tick={tick + refresh}
            pending={!!current}
            live={!approvals.error && status === "open"}
            replacement={replacement}
            minutes={minutesSince(item.requested_at, now)}
            onOpenNew={(next) => setSelected(next)}
            onDecision={() => {
              setDecidedIds((ids) => [...ids, identity(item)]);
              setSelected(item);
              reload();
            }}
          />
        )}
      </section>
    </main>
  );
}

function ApprovalCard({
  item,
  copy,
  tick,
  pending,
  live,
  replacement,
  minutes,
  onOpenNew,
  onDecision,
}: {
  item: ApprovalItem;
  copy: Copy;
  tick: number;
  pending: boolean;
  live: boolean;
  replacement: ApprovalItem | undefined;
  minutes: number;
  onOpenNew(item: ApprovalItem): void;
  onDecision(): void;
}) {
  const services = useServices();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [decided, setDecided] = useState<"approved" | "rejected" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const tech = item.technician_id;
  const superseded = !pending || stale;
  const disabled = !live || busy || decided !== null || superseded;

  async function decide(decision: "approved" | "rejected") {
    if (!services || disabled) return;
    setBusy(true);
    setError(null);
    try {
      await services.api.decideApproval(item.draft_id, {
        version: item.version,
        hash: item.canonical_hash,
        decision,
        note: note.trim() || undefined,
      });
      setDecided(decision);
      onDecision();
    } catch (cause) {
      if (
        cause instanceof ApiError &&
        ["STALE_VERSION", "APPROVAL_MISMATCH", "ILLEGAL_STATE"].includes(cause.code ?? "")
      ) {
        setStale(true);
        setError(copy.mgrStaleError);
        onDecision();
      } else setError(cause instanceof Error ? cause.message : copy.confirmFailed);
    } finally {
      setBusy(false);
    }
  }

  // Replaced by a new version or closed: say so, and offer the way to the new one. No decision
  // button and no "approved" wording is left on this card.
  if (superseded && !decided) {
    return (
      <section className="card manager-changed" aria-labelledby="approval-heading">
        <div className="approval-head">
          <h3 id="approval-heading">
            <span aria-hidden="true">⚠ </span>
            {replacement ? copy.mgrChanged(tech) : copy.mgrGone}
          </h3>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          {replacement && (
            <button type="button" className="primary brand" onClick={() => onOpenNew(replacement)}>
              {copy.mgrSeeNew}
            </button>
          )}
        </div>
      </section>
    );
  }

  return (
    <section className="card" aria-labelledby="approval-heading">
      <div className="approval-head">
        <div className="card-head">
          <h3 id="approval-heading">{copy.mgrWho(tech)}</h3>
          <Chip tone="warn">{copy.mgrWaitingFor(minutes)}</Chip>
        </div>
        <p className="sub">
          {item.client_name} · {item.serial_no} · {item.work_order_id}
        </p>
      </div>
      <div className="approval-section">
        <h4>{copy.mgrWhy}</h4>
        <ul className="reason-list">
          {item.reasons.map((reason) => (
            <li key={`${reason.rule}:${reason.code}`}>{managerReason(copy, reason, tech)}</li>
          ))}
        </ul>
      </div>
      <ActionTimeline
        workOrderId={item.work_order_id}
        tick={tick}
        compact
        title={copy.mgrAgentDid}
      />
      <div className="approval-section">
        <h4>{copy.mgrWhat}</h4>
        <ul className="manager-lines">
          {item.lines.map((line) => (
            <li key={line.part_id} className="manager-line">
              <strong>
                {formatQty(line.qty, line.unit)} {line.name}
              </strong>
              <span className="amount">
                {line.coverage === "covered" ? copy.covered : formatRupeesShort(line.amount_paise)}
              </span>
              {line.warehouse_id && <span className="where">{line.warehouse_id}</span>}
            </li>
          ))}
        </ul>
        <p className="manager-total">
          {copy.mgrCustomerTotal(formatRupeesShort(item.total_paise))}
        </p>
        <CapBar
          copy={copy}
          totalPaise={item.total_paise}
          techCapPaise={item.caps.tech_cap_paise}
          clientCapPaise={item.caps.client_cap_paise}
        />
        <div className="cap-legend">
          <p>{copy.mgrTechLimit(tech, formatRupeesShort(item.caps.tech_cap_paise))}</p>
          <p className="client">
            {copy.mgrClientLimit(formatRupeesShort(item.caps.client_cap_paise))}
          </p>
        </div>
      </div>
      {decided ? (
        <div className="approval-section">
          <p
            role="status"
            className={`banner decided ${decided === "approved" ? "banner-ok" : "banner-stop"}`}
          >
            {decided === "approved" ? copy.mgrDone(tech) : copy.mgrRejected(tech)}
          </p>
        </div>
      ) : (
        <>
          <div className="approval-section">
            <label className="note">
              {copy.mgrNote}
              <input
                value={note}
                maxLength={200}
                disabled={disabled}
                onChange={(event) => setNote(event.target.value)}
              />
            </label>
          </div>
          <div className="decision-bar">
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <div className="decision">
              <button
                type="button"
                className="primary go"
                disabled={disabled}
                onClick={() => void decide("approved")}
              >
                {busy ? copy.mgrSaving : copy.mgrApprove}
              </button>
              <button
                type="button"
                className="reject"
                disabled={disabled}
                onClick={() => void decide("rejected")}
              >
                {copy.mgrReject}
              </button>
            </div>
          </div>
        </>
      )}
      <div className="approval-section">
        <p className="muted safety">{copy.mgrSafety}</p>
        <details className="technical">
          <summary>{copy.details}</summary>
          <p className="muted">
            v{item.version} · <code>{shortHash(item.canonical_hash)}</code>
          </p>
        </details>
      </div>
    </section>
  );
}
