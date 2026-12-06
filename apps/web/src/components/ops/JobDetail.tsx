import { useState } from "react";
import type { Api, DispatchWorkOrder, JobSummary, ServiceReport } from "../../core/api";
import { toDraftModel } from "../../core/draftModel";
import { formatRupees } from "../../core/money";
import { formatStamp, formatWindow } from "../../core/jobInfo";
import { PRIORITY_WORD, statusWord } from "../../core/opsModel";
import { useDraft, useJobContext } from "../../hooks";
import { ActionTimeline } from "../ActionTimeline";
import { DraftCard } from "../DraftCard";
import { JobTimeline } from "../JobTimeline";
import { ErpDeliveryPanel } from "./ErpDeliveryPanel";
import { PartsToOrder } from "./PartsToOrder";
import { JobPanel } from "../JobPanel";
import { InvoiceStatus } from "../InvoiceStatus";
import { ReceiptPanel } from "../ReceiptPanel";
import { ReportBody } from "../report/ReportBody";
import { ReportLinks } from "../report/ReportLinks";
import { useCopy } from "../../copy";
import { Chip } from "../ui/Chip";
import { Icon } from "../ui/Icon";
import { Skeleton } from "../ui/Skeleton";

// One job, for Ops: who has it, what stage it is at, its draft and receipt, and what the agent
// did. A side panel on a wide screen, a screen of its own on a phone.
export function JobDetail({
  job,
  summary,
  api,
  tick,
  narrow,
  onChanged,
  onEdit,
  onClose,
}: {
  job: DispatchWorkOrder;
  summary: JobSummary | undefined;
  api: Api;
  tick: number;
  narrow: boolean;
  onChanged(): void;
  onEdit(job: DispatchWorkOrder): void;
  onClose(): void;
}) {
  const copy = useCopy();
  const context = useJobContext(job.work_order_id, tick);
  const draft = useDraft(summary?.draft_id, tick);
  const [report, setReport] = useState<ServiceReport | null>(null);
  const [reportError, setReportError] = useState<string | null>(null);
  return (
    <section className="ops-detail-panel" aria-label={`${job.work_order_id} ${job.client_name}`}>
      <header className="ops-detail-head">
        <button type="button" className="ops-back" onClick={onClose}>
          <Icon name="back" size={18} />
          {narrow ? "Back to the list" : "Close"}
        </button>
        <h2>
          {job.work_order_id} · {job.client_name}
        </h2>
        <p className="muted">
          {job.serial_no} · {job.equipment_model}
        </p>
        <dl className="facts">
          <dt>Status</dt>
          <dd>
            <Chip tone={job.status === "cancelled" ? "stop" : "info"}>
              {statusWord(job.status)}
            </Chip>
          </dd>
          <dt>Technician</dt>
          <dd>{job.assigned_to_name ?? (job.assigned_to ? job.assigned_to : "Open pool")}</dd>
          <dt>Priority</dt>
          <dd>{PRIORITY_WORD[job.priority]}</dd>
          <dt>Technician limit</dt>
          <dd className="money">{formatRupees(job.tech_cap_paise)}</dd>
          <dt>Symptom</dt>
          <dd>{job.symptom ?? "No symptom recorded"}</dd>
          {(job.site_name || job.site_address) && (
            <>
              <dt>Site</dt>
              <dd>{[job.site_name, job.site_address].filter(Boolean).join(", ")}</dd>
            </>
          )}
          {job.contact_name || job.contact_phone ? (
            <>
              <dt>Contact</dt>
              <dd>{[job.contact_name, job.contact_phone].filter(Boolean).join(" · ")}</dd>
            </>
          ) : null}
          {formatWindow(job.scheduled_from, job.scheduled_to) && (
            <>
              <dt>Visit window</dt>
              <dd>{formatWindow(job.scheduled_from, job.scheduled_to)}</dd>
            </>
          )}
          <dt>SLA due</dt>
          <dd>{formatStamp(job.sla_due_at)}</dd>
          {job.notes && (
            <>
              <dt>Notes</dt>
              <dd>{job.notes}</dd>
            </>
          )}
        </dl>
        {api.editJobDetails && (job.status === "open" || job.status === "authorised") && (
          <button type="button" className="sm" onClick={() => onEdit(job)}>
            Edit details
          </button>
        )}
      </header>
      {context.error && !context.data && (
        <p className="error" role="alert">
          {context.error}
        </p>
      )}
      {!context.data && !context.error && <Skeleton lines={3} />}
      {context.data && <JobPanel job={context.data} />}
      {context.data && <PartsToOrder context={context.data} api={api} onChanged={onChanged} />}
      <InvoiceStatus invoice={summary?.invoice} />
      {draft.data && <DraftCard draft={toDraftModel(draft.data)} />}
      {draft.data?.phase === "COMMITTED" && (
        <ReceiptPanel operationId={`OP-${draft.data.draft_id}`} tick={tick} />
      )}
      <ErpDeliveryPanel
        api={api}
        workOrderId={job.work_order_id}
        tick={tick}
        onChanged={onChanged}
      />
      <JobTimeline workOrderId={job.work_order_id} tick={tick} />
      <ActionTimeline workOrderId={job.work_order_id} tick={tick} />
      {api.getReport && (
        <div className="row">
          <button
            type="button"
            onClick={() => {
              setReportError(null);
              void api
                .getReport?.(job.work_order_id)
                .then(setReport)
                .catch((err) => setReportError(err instanceof Error ? err.message : String(err)));
            }}
          >
            Load service report
          </button>
          <a
            className="button"
            href={`/report/${encodeURIComponent(job.work_order_id)}`}
            target="_blank"
            rel="noreferrer"
          >
            {copy.report.print}
          </a>
          {reportError && (
            <p className="error" role="alert">
              {reportError}
            </p>
          )}
        </div>
      )}
      {report && report.work_order_id === job.work_order_id && (
        <>
          <p className="muted">
            {report.summary} (Net: {formatRupees(report.net_paise)})
          </p>
          <ReportBody doc={report} copy={copy} />
        </>
      )}
      {api.listReportLinks && (
        <ReportLinks copy={copy} api={api} workOrderId={job.work_order_id} tick={tick} />
      )}
    </section>
  );
}
