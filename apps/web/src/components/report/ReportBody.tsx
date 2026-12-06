import type { ReportDoc, TimelineEntry } from "../../core/api";
import type { Copy } from "../../core/copy";
import { formatStamp, formatWindow } from "../../core/jobInfo";
import { formatQty } from "../../core/units";
import { formatRupees } from "../../core/money";

// The service report as a document: what was wrong, the parts, the notes, the photos, the
// customer's sign-off and (on the customer link) the progress of the job. The staff view, the
// print view and the customer link all draw this one component, so they cannot drift apart.
export function ReportBody({
  doc,
  copy,
  timeline,
}: {
  doc: ReportDoc;
  copy: Copy;
  timeline?: TimelineEntry[];
}) {
  const r = copy.report;
  const site = [doc.site_name, doc.site_address].filter(Boolean).join(", ");
  const window = formatWindow(doc.scheduled_from, doc.scheduled_to);
  return (
    <article className="report-doc">
      <header>
        <h2>
          {doc.work_order_id} · {doc.client_name}
        </h2>
        <p className="muted">
          {doc.serial_no} · {doc.equipment_model}
        </p>
      </header>
      <dl className="facts">
        {doc.symptom && (
          <>
            <dt>{r.complaint}</dt>
            <dd>{doc.symptom}</dd>
          </>
        )}
        {site && (
          <>
            <dt>{r.site}</dt>
            <dd>{site}</dd>
          </>
        )}
        {window && (
          <>
            <dt>{r.visit}</dt>
            <dd>{window}</dd>
          </>
        )}
      </dl>

      <section aria-label={r.partsTitle}>
        <h3>{r.partsTitle}</h3>
        {doc.lines.length === 0 ? (
          <p className="muted">{r.noParts}</p>
        ) : (
          <ul className="report-lines">
            {doc.lines.map((line, i) => (
              <li key={`${line.name}-${i}`}>
                <span>
                  {line.name} · {formatQty(line.qty, line.unit)}
                </span>
                <span className="muted">{line.billable ? r.charged : r.covered}</span>
                <span className="tnum">{formatRupees(line.amount_paise)}</span>
              </li>
            ))}
          </ul>
        )}
        <p>
          <strong>{r.net}</strong> <span className="tnum">{formatRupees(doc.net_paise)}</span>
        </p>
      </section>

      {doc.notes && (
        <section aria-label={r.notesTitle}>
          <h3>{r.notesTitle}</h3>
          <p className="report-notes">{doc.notes}</p>
        </section>
      )}

      {doc.photos.length > 0 && (
        <section aria-label={r.photosTitle}>
          <h3>{r.photosTitle}</h3>
          <ul className="report-photos">
            {doc.photos.map((photo) => (
              <li key={photo.id}>
                {photo.url ? (
                  <img
                    src={photo.url}
                    alt={r.photoAlt(photo.kind === "before" ? r.before : r.after)}
                  />
                ) : (
                  <span className="muted">{r.photoAlt(photo.kind)}</span>
                )}
                <small>{photo.kind === "before" ? r.before : r.after}</small>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-label={r.signTitle}>
        <h3>{r.signTitle}</h3>
        {doc.signoff ? (
          <>
            {doc.signoff.kind === "drawn" ? (
              <img className="report-signature" src={doc.signoff.data} alt={doc.signoff.name} />
            ) : (
              <p className="report-typed-signature">{doc.signoff.data}</p>
            )}
            <p>{r.signedBy(doc.signoff.name, formatStamp(doc.signoff.at) ?? doc.signoff.at)}</p>
          </>
        ) : (
          <p className="muted">{r.notSigned}</p>
        )}
      </section>

      {timeline && timeline.length > 0 && (
        <section aria-label={r.customerProgress}>
          <h3>{r.customerProgress}</h3>
          <ol className="report-progress">
            {timeline.map((entry) => (
              <li key={entry.id}>
                <span className="trace-time">{formatStamp(entry.at) ?? ""}</span>{" "}
                {copy.timeline.kinds[entry.kind]}
                {entry.refs.map((ref) => (
                  <code key={ref}> {ref}</code>
                ))}
              </li>
            ))}
          </ol>
        </section>
      )}
    </article>
  );
}
