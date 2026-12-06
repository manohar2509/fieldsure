import { useState } from "react";
import { ApiError, type ApprovalItem } from "../../core/api";
import type { Copy } from "../../core/copy";
import { ageLabel, secondsSince, type RepeatRepair } from "../../core/dashboard";
import { formatRupeesShort } from "../../core/money";
import { formatQty } from "../../core/units";
import { useServices } from "../../services";
import { ActionTimeline } from "../ActionTimeline";
import { JobTimeline } from "../JobTimeline";
import { Chip } from "../ui/Chip";
import { Icon } from "../ui/Icon";
import { LimitMeter } from "../ui/LimitMeter";
import { groupByPart } from "../../core/portions";
import { describeChange, overSentences, partSourceWords, reasonGroups } from "./managerModel";
import { RejectDialog } from "./RejectDialog";

export interface ManagerFacts {
  /** Other requests from the same technician that wait for this manager. */
  othersWaiting: number;
  authorisedPaise: number | null;
  limitPaise: number | null;
  repeats: RepeatRepair[];
}

// One request, read in the order a decision needs: how much and how far over the limits, why it
// needs a person, what is on the order, then the pinned decision bar. A request the technician
// changed, or that is closed, says so and cannot be decided; no stale call is made. Version and
// hash are sent with the decision and are not the point of the screen.
export function RequestDetail({
  item,
  copy,
  now,
  tech,
  facts,
  pending,
  replacement,
  live,
  guarded,
  tick,
  narrow,
  onBack,
  onOpenNew,
  onDecided,
  onStale,
}: {
  item: ApprovalItem;
  copy: Copy;
  now: number;
  tech: string;
  facts: ManagerFacts;
  pending: boolean;
  replacement: ApprovalItem | undefined;
  live: boolean;
  guarded: boolean;
  tick: number;
  narrow: boolean;
  onBack(): void;
  onOpenNew(item: ApprovalItem): void;
  onDecided(text: string): void;
  onStale(): void;
}) {
  const services = useServices();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const superseded = !pending || stale;
  const disabled = !live || busy || superseded || guarded;
  const seconds = secondsSince(item.requested_at, now);
  const earlier = facts.repeats
    .filter((repeat) => repeat.serial_no === item.serial_no)
    .reduce((sum, repeat) => sum + repeat.times, 0);
  const amount = formatRupeesShort(item.total_paise);
  const sentences = overSentences(copy, item, tech);
  const over = item.caps.over_tech_paise > 0 || item.caps.over_client_paise > 0;

  async function decide(decision: "approved" | "rejected", note?: string) {
    if (!services || disabled) return;
    setBusy(true);
    setError(null);
    try {
      await services.api.decideApproval(item.draft_id, {
        version: item.version,
        hash: item.canonical_hash,
        decision,
        note: note || undefined,
      });
      setRejecting(false);
      onDecided(decision === "approved" ? copy.mgrDone(tech) : copy.mgrRejected(tech));
    } catch (cause) {
      if (
        cause instanceof ApiError &&
        ["STALE_VERSION", "APPROVAL_MISMATCH", "ILLEGAL_STATE"].includes(cause.code ?? "")
      ) {
        setStale(true);
        setError(copy.mgrStaleError);
        setRejecting(false);
        onStale();
      } else setError(cause instanceof Error ? cause.message : copy.confirmFailed);
      setBusy(false);
    }
  }

  const changes = replacement ? describeChange(copy, item, replacement) : [];
  return (
    <section className="mgr-detail" aria-label={`${item.client_name} ${item.serial_no}`}>
      <header className="mgr-detail-head">
        {narrow && (
          <button type="button" className="mgr-back" onClick={onBack}>
            <Icon name="back" size={18} />
            {copy.mgrx.backToList}
          </button>
        )}
        <div className="mgr-detail-title">
          <div>
            <h2>
              {item.client_name} · {item.serial_no}
            </h2>
            <p className="muted">{copy.mgrx.asked(tech, item.work_order_id, ageLabel(seconds))}</p>
          </div>
          <Chip tone={superseded ? "neutral" : "warn"}>{copy.mgrx.needsManager}</Chip>
        </div>
      </header>

      <div className="mgr-detail-body">
        <section className="mgr-full mgr-job-info" aria-label={copy.jobInfo.symptomTitle}>
          <h3>{copy.jobInfo.symptomTitle}</h3>
          <p>{item.symptom ?? copy.jobInfo.noSymptom}</p>
          {item.site_name && (
            <p className="muted">
              {copy.jobInfo.siteTitle}: {item.site_name}
            </p>
          )}
        </section>
        {superseded && (
          <div className="attn mgr-full" role="alert" data-never-fade="true">
            <h3>
              <Icon name="alert" size={18} />
              {replacement ? copy.mgrx.changedTitle(tech) : copy.mgrx.closedTitle}
            </h3>
            <p>{replacement ? copy.mgrx.changedBody : copy.mgrx.closedBody}</p>
            {changes.length > 0 && (
              <ul>
                {changes.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className={`card mgr-amount${superseded ? " superseded" : ""}`}>
          <p className="mgr-label">{copy.mgrx.customerPays}</p>
          <p className="mgr-hero tnum">{amount}</p>
          {sentences.map((line) => (
            <p key={line} className={over ? "mgr-over" : "muted"}>
              {line}
            </p>
          ))}
          <LimitMeter
            totalPaise={item.total_paise}
            totalLabel={copy.mgrTotalMark}
            marks={[
              { label: copy.mgrTechMark, paise: item.caps.tech_cap_paise },
              { label: copy.mgrClientMark, paise: item.caps.client_cap_paise },
            ]}
            format={formatRupeesShort}
          />
        </div>

        <div className="card mgr-context">
          <p className="mgr-label">{copy.mgrx.context}</p>
          <dl>
            <div>
              <dt>{copy.mgrx.othersWaiting(tech)}</dt>
              <dd>
                {facts.othersWaiting > 0
                  ? copy.mgrx.nWaiting(facts.othersWaiting)
                  : copy.mgrx.noneWaiting}
              </dd>
            </div>
            {facts.authorisedPaise !== null && facts.limitPaise !== null && (
              <div>
                <dt>{copy.mgrx.authorisedWeek}</dt>
                <dd className="tnum">
                  {copy.mgrx.ofLimit(
                    formatRupeesShort(facts.authorisedPaise),
                    formatRupeesShort(facts.limitPaise),
                  )}
                </dd>
              </div>
            )}
            <div>
              <dt>{copy.mgrx.unitHistory}</dt>
              <dd>{earlier > 0 ? copy.mgrx.earlier(earlier) : copy.mgrx.noEarlier}</dd>
            </div>
          </dl>
        </div>

        <div className="card mgr-why">
          <p className="mgr-label">{copy.mgrx.why}</p>
          <ul className="mgr-marks">
            {reasonGroups(copy, item, tech).map((group) => (
              <li key={group.key}>
                <span className="order-mark mark-warn" aria-hidden="true">
                  <Icon name="alert" size={16} />
                </span>
                <span className="mgr-line-main">
                  <strong>{group.text}</strong>
                  {group.evidence.map((line) => (
                    <small key={line}>{line}</small>
                  ))}
                </span>
              </li>
            ))}
            {item.caps.over_client_paise > 0 && (
              <li>
                <span className="order-mark mark-stop" aria-hidden="true">
                  <Icon name="close" size={16} />
                </span>
                <span>{copy.mgrOverClient}</span>
              </li>
            )}
          </ul>
        </div>

        <div className="card mgr-what">
          <p className="mgr-label">{copy.mgrx.what}</p>
          <ul className="mgr-marks">
            {groupByPart(item.lines).map(({ line, portions }) => {
              const covered = line.coverage === "covered";
              const source = partSourceWords(copy, portions, (qty) => formatQty(qty, line.unit));
              return (
                <li key={line.part_id}>
                  <span className="order-mark mark-ok" aria-hidden="true">
                    <Icon name="check" size={16} />
                  </span>
                  <span className="mgr-line-main">
                    <strong>{line.name}</strong>
                    <small>
                      {[covered ? copy.mgrx.coveredBy : copy.mgrx.youPay, source]
                        .filter(Boolean)
                        .join(" · ")}
                    </small>
                  </span>
                  <span className="mgr-line-qty tnum">
                    {formatQty(line.qty, line.unit)}
                    <small>{formatRupeesShort(line.amount_paise)}</small>
                  </span>
                </li>
              );
            })}
          </ul>
          {item.procurement_cost_paise > 0 && (
            <p className="muted">
              {copy.partOrderCost(formatRupeesShort(item.procurement_cost_paise))}
            </p>
          )}
        </div>

        <p className="mgr-full">
          <a
            href={`/report/${encodeURIComponent(item.work_order_id)}`}
            target="_blank"
            rel="noreferrer"
          >
            {copy.report.reportButton}
          </a>
        </p>

        <details
          className="card mgr-full mgr-log"
          onToggle={(event) => setLogOpen(event.currentTarget.open)}
        >
          <summary>{copy.mgrAgentDid}</summary>
          {logOpen && (
            <>
              <JobTimeline workOrderId={item.work_order_id} tick={tick} compact />
              <ActionTimeline
                workOrderId={item.work_order_id}
                tick={tick}
                compact
                title={copy.mgrAgentDid}
              />
            </>
          )}
        </details>
      </div>

      <footer className="mgr-bar">
        {(error || !live) && (
          <p role="alert" className="error mgr-bar-error">
            {!live ? copy.mgrNoConnection : error}
          </p>
        )}
        <p className="mgr-safety">{copy.mgrSafety}</p>
        {superseded ? (
          <button
            type="button"
            className="brand primary"
            onClick={() => (replacement ? onOpenNew(replacement) : onBack())}
          >
            {replacement ? copy.mgrx.openNew : copy.mgrx.backToList}
          </button>
        ) : (
          <>
            <button
              type="button"
              className="reject"
              disabled={disabled}
              onClick={() => setRejecting(true)}
            >
              {copy.mgrReject}
            </button>
            <button
              type="button"
              className="brand primary"
              disabled={disabled}
              onClick={() => void decide("approved")}
            >
              {busy ? copy.mgrSaving : copy.mgrx.approveAmount(amount)}
            </button>
          </>
        )}
      </footer>

      {rejecting && (
        <RejectDialog
          copy={copy}
          tech={tech}
          busy={busy}
          error={error}
          onBack={() => setRejecting(false)}
          onConfirm={(note) => void decide("rejected", note)}
        />
      )}
    </section>
  );
}
