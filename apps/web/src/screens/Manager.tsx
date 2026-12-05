import { useEffect, useReducer, useRef, useState } from "react";
import { ActionTimeline } from "../components/ActionTimeline";
import { DashError, StatTile, Widget } from "../components/dash/StatTile";
import { ApprovalSheet } from "../components/ui/ApprovalSheet";
import { Chip, type Tone } from "../components/ui/Chip";
import { DataTable, type Column } from "../components/ui/DataTable";
import { EmptyState } from "../components/ui/EmptyState";
import { LimitMeter } from "../components/ui/LimitMeter";
import { RiskBadge, type RiskLevel } from "../components/ui/RiskBadge";
import { Skeleton } from "../components/ui/Skeleton";
import { ToastRegion, useToasts } from "../components/ui/Toasts";
import { CopyProvider, useCopy } from "../copy";
import type { ApprovalItem } from "../core/api";
import { ApiError } from "../core/api";
import type { UserAccount } from "../core/auth";
import type { Copy } from "../core/copy";
import {
  ageBand,
  ageLabel,
  clockTime,
  secondsSince,
  type ManagerDashboard,
  type RepeatRepair,
  type TeamMember,
} from "../core/dashboard";
import { shortHash } from "../core/draftModel";
import { formatRupeesShort } from "../core/money";
import { managerReason } from "../core/reasons";
import { useDashboard } from "../core/useDashboard";
import { useLiveTick } from "../core/useLiveTick";
import { formatQty } from "../core/units";
import { useCuePlayer, useDocumentTitle, useResource, useWakeLock } from "../hooks";
import { useServices } from "../services";

const identity = (item: ApprovalItem) => `${item.draft_id}:${item.version}:${item.canonical_hash}`;

export function Manager({ user }: { user?: UserAccount } = {}) {
  return (
    <CopyProvider language={user?.language ?? "en"}>
      <ManagerScreen user={user} />
    </CopyProvider>
  );
}

const BAND_TONE: Record<ReturnType<typeof ageBand>, Tone> = {
  fresh: "neutral",
  waiting: "warn",
  late: "stop",
};

// The server's findings as the badge level. The browser does not score anything: no findings is
// clear, any finding that blocks is stop, anything else asks for a review.
function riskLevel(item: ApprovalItem): RiskLevel {
  if (item.reasons.some((reason) => reason.severity === "block")) return "stop";
  return item.reasons.length > 0 ? "review" : "clear";
}

// The repeat-repair finding carries the server's evidence (which job, how many days ago), so it
// is shown in full next to the fixed sentence. Other findings use the fixed sentence.
function reasonText(copy: Copy, reason: ApprovalItem["reasons"][number], tech: string): string {
  const fixed = managerReason(copy, reason, tech);
  return reason.code === "REPEAT_REPAIR" && reason.message ? `${fixed}: ${reason.message}` : fixed;
}

function ManagerScreen({ user }: { user?: UserAccount }) {
  const services = useServices();
  const copy = useCopy();
  const [refresh, reload] = useReducer((n: number) => n + 1, 0);
  const live = useLiveTick();
  const tick = live.tick + refresh;
  const { toasts, push, dismiss } = useToasts();
  const approvals = useResource(
    services ? "approvals" : null,
    () => services!.api.listApprovals(),
    tick,
  );
  const dashboard = useDashboard(tick);
  const mgr = dashboard.data?.manager ?? null;
  const [selected, setSelected] = useState<ApprovalItem | null>(null);
  const items = [...(approvals.data?.items ?? [])].sort(
    (a, b) => Date.parse(a.requested_at) - Date.parse(b.requested_at),
  );
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  const names = new Map((mgr?.team ?? []).map((member) => [member.id, member.name]));
  const nameOf = (id: string) => names.get(id) ?? id;

  // A new request makes a sound and a vibration once, a toast once, shows in the page title, and
  // keeps the screen awake while this page is open.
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
    const fresh = loaded.items.filter((request) => !known.has(identity(request)));
    ids.forEach((id) => known.add(id));
    if (fresh.length > 0) {
      cues.play("arrival");
      push(copy.dash.toastArrived(fresh[0]!.work_order_id));
    }
    // The toast words come from the language, which does not change on this screen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, cues, push]);

  const current = selected && items.find((candidate) => identity(candidate) === identity(selected));
  const replacement = selected
    ? items.find(
        (other) => other.draft_id === selected.draft_id && identity(other) !== identity(selected),
      )
    : undefined;
  const cancellations = approvals.data?.cancellations ?? [];
  const connected = !approvals.error && live.status === "open";
  const dashLoading = !dashboard.data && !dashboard.error;
  const dashFailed = !mgr && !dashLoading;
  const secondsOldest = items[0] ? secondsSince(items[0].requested_at, now) : null;
  const bands = { fresh: 0, waiting: 0, late: 0 };
  for (const request of items) bands[ageBand(secondsSince(request.requested_at, now))] += 1;

  const region = user?.region;
  const limit = mgr?.limit_paise ?? user?.approval_limit_paise ?? null;

  return (
    <main className="manager">
      <div className="page-head">
        <div>
          <h1>{copy.dash.pageTitle}</h1>
          <p className="sub">
            {[
              region,
              limit !== null ? `${copy.dash.limitMark} ${formatRupeesShort(limit)}` : null,
              mgr ? copy.dash.teamCount(mgr.team.length) : null,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
      </div>
      {!connected && (
        <p className="banner banner-stop" role="status">
          {copy.mgrNoConnection}
        </p>
      )}

      {dashLoading ? (
        <Skeleton lines={2} onRetry={reload} failedText={copy.ui.skeletonFailed} />
      ) : (
        <div className="stat-grid">
          <StatTile
            label={copy.dash.waitingForYou}
            copy={copy}
            tone={items.length === 0 ? "plain" : bands.late > 0 ? "stop" : "warn"}
            value={approvals.data ? items.length : null}
            sub={
              secondsOldest === null
                ? copy.dash.nothingOld
                : copy.dash.oldest(ageLabel(secondsOldest))
            }
            onRetry={reload}
          >
            {items.length > 0 && (
              <ul className="band-list">
                <li>
                  <span>{copy.dash.bandFresh}</span>
                  <span className="num">{bands.fresh}</span>
                </li>
                <li>
                  <span>{copy.dash.bandWaiting}</span>
                  <span className="num">{bands.waiting}</span>
                </li>
                <li>
                  <span>{copy.dash.bandLate}</span>
                  <span className="num">{bands.late}</span>
                </li>
              </ul>
            )}
          </StatTile>
          <StatTile
            label={copy.dash.decided24}
            copy={copy}
            value={mgr ? mgr.decided_24h.approved + mgr.decided_24h.rejected : null}
            sub={mgr && copy.dash.decidedLine(mgr.decided_24h.approved, mgr.decided_24h.rejected)}
            onRetry={reload}
          />
          <StatTile
            label={copy.dash.median7}
            copy={copy}
            value={
              mgr
                ? mgr.median_decide_seconds_7d === null
                  ? mgr.decisions_7d === 0
                    ? copy.dash.median7None
                    : null
                  : ageLabel(mgr.median_decide_seconds_7d)
                : null
            }
            sub={mgr && copy.dash.median7Sub(mgr.decisions_7d)}
            onRetry={reload}
          />
          <StatTile
            label={copy.dash.authorised7}
            copy={copy}
            value={mgr ? formatRupeesShort(mgr.authorised_7d_paise) : null}
            sub={mgr && mgr.limit_paise === null ? copy.dash.noLimit : undefined}
            onRetry={reload}
          >
            {mgr && mgr.limit_paise !== null && (
              <LimitMeter
                totalPaise={mgr.authorised_7d_paise}
                totalLabel={copy.dash.authorised7}
                marks={[{ label: copy.dash.limitMark, paise: mgr.limit_paise }]}
                format={formatRupeesShort}
              />
            )}
          </StatTile>
        </div>
      )}

      <div className="dash-grid two">
        <section className="stack" aria-labelledby="queue-heading">
          <div className="section-title">
            <h2 id="queue-heading">{copy.mgrTitle(items.length)}</h2>
            <span className="muted">{copy.dash.queueSub}</span>
          </div>
          {approvals.error && (
            <div className="card dash-error" role="alert">
              <p>{approvals.error}</p>
              <button type="button" onClick={reload}>
                {copy.dash.tryAgain}
              </button>
            </div>
          )}
          {!approvals.data && !approvals.error && (
            <Skeleton lines={3} onRetry={reload} failedText={copy.ui.skeletonFailed} />
          )}
          {items.length === 0 && approvals.data && !approvals.error && (
            <EmptyState icon="check" title={copy.mgrNone}>
              {copy.dash.mgrNoneHelp}
            </EmptyState>
          )}
          {items.length > 0 && (
            <ul className="approval-cards">
              {items.map((request) => (
                <li key={identity(request)}>
                  <ApprovalSummary
                    item={request}
                    copy={copy}
                    now={now}
                    tech={nameOf(request.technician_id)}
                    repeats={mgr?.repeats ?? []}
                    onOpen={() => setSelected(request)}
                  />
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

        <div className="stack-lg">
          {dashLoading && (
            <Skeleton lines={4} onRetry={reload} failedText={copy.ui.skeletonFailed} />
          )}
          {dashFailed && <DashError copy={copy} onRetry={reload} />}
          {mgr && <ManagerWidgets mgr={mgr} copy={copy} />}
        </div>
      </div>

      {selected && (
        <ApprovalDecision
          key={identity(selected)}
          item={selected}
          copy={copy}
          now={now}
          tech={nameOf(selected.technician_id)}
          repeats={mgr?.repeats ?? []}
          pending={!!current}
          live={connected}
          tick={tick}
          replacement={replacement}
          onOpenNew={setSelected}
          onClose={() => setSelected(null)}
          onDecided={(text) => {
            push(text);
            setSelected(null);
            reload();
          }}
          onStale={reload}
        />
      )}
      <ToastRegion toasts={toasts} onDismiss={dismiss} />
    </main>
  );
}

function ApprovalSummary({
  item,
  copy,
  now,
  tech,
  repeats,
  onOpen,
}: {
  item: ApprovalItem;
  copy: Copy;
  now: number;
  tech: string;
  repeats: RepeatRepair[];
  onOpen(): void;
}) {
  const seconds = secondsSince(item.requested_at, now);
  const band = ageBand(seconds);
  const minutes = Math.floor(seconds / 60);
  const earlier = repeats.filter((repeat) => repeat.serial_no === item.serial_no);
  const headingId = `approval-${item.draft_id}-${item.version}`;
  return (
    <article className={`card approval-card band-${band}`} aria-labelledby={headingId}>
      <div className="card-head">
        <div>
          <h3 id={headingId}>{copy.mgrWho(tech)}</h3>
          <p className="sub">
            {item.client_name} · {item.serial_no} · {item.work_order_id}
          </p>
        </div>
        <Chip tone={BAND_TONE[band]}>{copy.mgrWaitingFor(minutes)}</Chip>
      </div>
      <div className="head-chips">
        <RiskBadge
          level={riskLevel(item)}
          reasons={item.reasons.map((reason) => ({
            text: reasonText(copy, reason, tech),
            rule: reason.rule,
          }))}
          copy={copy}
        />
      </div>
      <div className="request-words">
        <p>
          {item.lines
            .map(
              (line) =>
                `${formatQty(line.qty, line.unit)} ${line.name}${line.coverage === "covered" ? ` (${copy.dash.covered})` : ""}`,
            )
            .join(", ")}
        </p>
        <p className="amount">{copy.mgrCustomerTotal(formatRupeesShort(item.total_paise))}</p>
      </div>
      <LimitMeter
        totalPaise={item.total_paise}
        totalLabel={copy.mgrTotalMark}
        marks={[
          { label: copy.mgrTechMark, paise: item.caps.tech_cap_paise },
          { label: copy.mgrClientMark, paise: item.caps.client_cap_paise },
        ]}
        format={formatRupeesShort}
      />
      {earlier.map((repeat) => (
        <p className="repeat-note" key={repeat.part_id}>
          {copy.dash.repLine(
            repeat.part_name,
            repeat.times,
            repeat.days_since_last,
            repeat.last_work_order_id,
          )}
        </p>
      ))}
      <button type="button" className="primary review-button" onClick={onOpen}>
        {copy.dash.review}
      </button>
    </article>
  );
}

// The decision itself. Approve and Reject are bound to the version and hash of the request that
// is on screen, as before. A request the technician changed, or that is closed, says so and
// cannot be decided; no stale call is made.
function ApprovalDecision({
  item,
  copy,
  now,
  tech,
  repeats,
  pending,
  live,
  tick,
  replacement,
  onOpenNew,
  onClose,
  onDecided,
  onStale,
}: {
  item: ApprovalItem;
  copy: Copy;
  now: number;
  tech: string;
  repeats: RepeatRepair[];
  pending: boolean;
  live: boolean;
  tick: number;
  replacement: ApprovalItem | undefined;
  onOpenNew(item: ApprovalItem): void;
  onClose(): void;
  onDecided(text: string): void;
  onStale(): void;
}) {
  const services = useServices();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const superseded = !pending || stale;
  const disabled = !live || busy || superseded;
  const minutes = Math.floor(secondsSince(item.requested_at, now) / 60);
  const earlier = repeats.filter((repeat) => repeat.serial_no === item.serial_no);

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
      onDecided(decision === "approved" ? copy.mgrDone(tech) : copy.mgrRejected(tech));
    } catch (cause) {
      if (
        cause instanceof ApiError &&
        ["STALE_VERSION", "APPROVAL_MISMATCH", "ILLEGAL_STATE"].includes(cause.code ?? "")
      ) {
        setStale(true);
        setError(copy.mgrStaleError);
        onStale();
      } else setError(cause instanceof Error ? cause.message : copy.confirmFailed);
      setBusy(false);
    }
  }

  return (
    <ApprovalSheet
      title={copy.mgrWho(tech)}
      closeLabel={copy.dash.closeSheet}
      versionKey={identity(item)}
      meta={
        <>
          <p className="sub">
            {item.client_name} · {item.serial_no} · {item.work_order_id}
          </p>
          <Chip tone={BAND_TONE[ageBand(minutes * 60)]}>{copy.mgrWaitingFor(minutes)}</Chip>
        </>
      }
      stale={
        superseded
          ? {
              text: replacement ? copy.mgrChanged(tech) : copy.mgrGone,
              seeNewLabel: replacement ? copy.mgrSeeNew : copy.dash.closeSheet,
              onSeeNew: replacement ? () => onOpenNew(replacement) : onClose,
            }
          : null
      }
      why={
        <>
          <h4>{copy.mgrWhy}</h4>
          <RiskBadge
            level={riskLevel(item)}
            defaultOpen
            copy={copy}
            reasons={item.reasons.map((reason) => ({
              text: reasonText(copy, reason, tech),
              rule: reason.rule,
            }))}
          />
        </>
      }
      total={copy.mgrCustomerTotal(formatRupeesShort(item.total_paise))}
      limit={
        <>
          <LimitMeter
            totalPaise={item.total_paise}
            totalLabel={copy.mgrTotalMark}
            marks={[
              { label: copy.mgrTechMark, paise: item.caps.tech_cap_paise },
              { label: copy.mgrClientMark, paise: item.caps.client_cap_paise },
            ]}
            format={formatRupeesShort}
          />
          <p className="muted">
            {copy.mgrTechLimit(tech, formatRupeesShort(item.caps.tech_cap_paise))}
          </p>
          <p className="muted">
            {copy.mgrClientLimit(formatRupeesShort(item.caps.client_cap_paise))}
          </p>
          {item.caps.committed_paise > 0 && (
            <p className="muted">
              {copy.dash.committedLine(formatRupeesShort(item.caps.committed_paise))}
            </p>
          )}
        </>
      }
      note={
        <label className="note">
          {copy.mgrNote}
          <input
            value={note}
            maxLength={200}
            disabled={disabled}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
      }
      approveLabel={busy ? copy.mgrSaving : copy.mgrApprove}
      rejectLabel={copy.mgrReject}
      safetyLine={`${copy.mgrSafety} v${item.version} ${shortHash(item.canonical_hash)}`}
      disabled={disabled}
      error={!live ? copy.mgrNoConnection : error}
      onApprove={() => void decide("approved")}
      onReject={() => void decide("rejected")}
      onClose={onClose}
    >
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
      {earlier.length > 0 && (
        <>
          <h4>{copy.dash.repHistory}</h4>
          {earlier.map((repeat) => (
            <p className="repeat-note" key={repeat.part_id}>
              {copy.dash.repLine(
                repeat.part_name,
                repeat.times,
                repeat.days_since_last,
                repeat.last_work_order_id,
              )}
            </p>
          ))}
        </>
      )}
      <ActionTimeline
        workOrderId={item.work_order_id}
        tick={tick}
        compact
        title={copy.mgrAgentDid}
      />
    </ApprovalSheet>
  );
}

function ManagerWidgets({ mgr, copy }: { mgr: ManagerDashboard; copy: Copy }) {
  const state = (member: TeamMember): { text: string; tone: Tone } =>
    member.state === "on_call"
      ? { text: copy.dash.stateOnCall, tone: "ok" }
      : member.state === "waiting_on_manager"
        ? { text: copy.dash.stateWaiting, tone: "warn" }
        : { text: copy.dash.stateIdle, tone: "neutral" };
  const teamColumns: Column<TeamMember>[] = [
    {
      key: "tech",
      header: copy.dash.colTech,
      title: true,
      cell: (member) => (
        <>
          {member.name}
          {member.employee_code && <small className="muted"> · {member.employee_code}</small>}
        </>
      ),
    },
    {
      key: "state",
      header: copy.dash.colState,
      cell: (member) => <Chip tone={state(member).tone}>{state(member).text}</Chip>,
    },
    {
      key: "open",
      header: copy.dash.colOpen,
      align: "end",
      cell: (member) => <span className="tnum">{member.open_jobs}</span>,
    },
    {
      key: "waiting",
      header: copy.dash.colWaiting,
      align: "end",
      cell: (member) =>
        member.waiting_count > 0 ? (
          <span className="tnum">
            {member.waiting_count}
            {member.waiting_paise !== null && ` · ${formatRupeesShort(member.waiting_paise)}`}
          </span>
        ) : (
          "-"
        ),
    },
  ];
  const repeatColumns: Column<RepeatRepair>[] = [
    {
      key: "unit",
      header: copy.dash.colUnit,
      title: true,
      cell: (repeat) => (
        <>
          {repeat.serial_no}
          <small className="muted"> · {repeat.client_name}</small>
        </>
      ),
    },
    { key: "part", header: copy.dash.colPart, cell: (repeat) => repeat.part_name },
    {
      key: "times",
      header: copy.dash.colTimes,
      align: "end",
      cell: (repeat) => <span className="tnum">{repeat.times}</span>,
    },
    {
      key: "last",
      header: copy.dash.colLast,
      cell: (repeat) =>
        `${copy.dash.daysAgo(repeat.days_since_last)} · ${repeat.last_work_order_id}`,
    },
  ];
  const historyColumns: Column<ManagerDashboard["history"][number]>[] = [
    {
      key: "job",
      header: copy.dash.colJob,
      title: true,
      cell: (row) => (
        <>
          {row.work_order_id}
          <small className="muted"> · {row.technician_name}</small>
        </>
      ),
    },
    {
      key: "decision",
      header: copy.dash.colDecision,
      cell: (row) => (
        <Chip tone={row.superseded ? "neutral" : row.decision === "approved" ? "ok" : "stop"}>
          {row.superseded
            ? copy.dash.superseded
            : row.decision === "approved"
              ? copy.dash.approved
              : copy.dash.rejected}
        </Chip>
      ),
    },
    {
      key: "amount",
      header: "₹",
      align: "end",
      cell: (row) => <span className="money">{formatRupeesShort(row.total_paise)}</span>,
    },
    { key: "note", header: copy.dash.colNote, hideNarrow: true, cell: (row) => row.note || "-" },
    { key: "wait", header: copy.dash.colWait, cell: (row) => ageLabel(row.wait_seconds) },
    { key: "at", header: "", hideNarrow: true, cell: (row) => clockTime(row.decided_at) },
  ];
  return (
    <>
      <Widget id="team-heading" title={copy.dash.team}>
        {mgr.team.length === 0 ? (
          <p className="muted">{copy.dash.teamNone}</p>
        ) : (
          <DataTable
            caption={copy.dash.team}
            columns={teamColumns}
            rows={mgr.team}
            rowKey={(member) => member.id}
          />
        )}
      </Widget>
      <Widget id="repeats-heading" title={copy.dash.repeats}>
        {mgr.repeats.length === 0 ? (
          <p className="muted">{copy.dash.repeatsNone}</p>
        ) : (
          <DataTable
            caption={copy.dash.repeats}
            columns={repeatColumns}
            rows={mgr.repeats}
            rowKey={(repeat) => `${repeat.serial_no}:${repeat.part_id}`}
          />
        )}
      </Widget>
      <Widget id="history-heading" title={copy.dash.history}>
        {mgr.history.length === 0 ? (
          <p className="muted">{copy.dash.historyNone}</p>
        ) : (
          <DataTable
            caption={copy.dash.history}
            columns={historyColumns}
            rows={mgr.history.slice(0, 8)}
            rowKey={(row) => `${row.draft_id}:${row.decided_at}`}
          />
        )}
      </Widget>
    </>
  );
}
