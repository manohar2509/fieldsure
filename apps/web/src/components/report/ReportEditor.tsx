import { useState } from "react";
import { ApiError } from "../../core/api";
import type { Copy } from "../../core/copy";
import { useResource } from "../../hooks";
import { useServices } from "../../services";
import { SignaturePad } from "./SignaturePad";

type Kind = "before" | "after";

// The technician's part of the service report: work notes, before and after photos, and the
// customer's sign-off. The server fences every write with the report version; a stale save is
// answered with a fresh copy and a plain message, never overwritten silently.
export function ReportEditor({
  copy,
  workOrderId,
  tick,
}: {
  copy: Copy;
  workOrderId: string;
  tick: number;
}) {
  const r = copy.report;
  const services = useServices();
  const api = services?.api;
  const [rev, setRev] = useState(0);
  const loaded = useResource(
    api?.getReport ? `report:${workOrderId}` : null,
    () => api!.getReport!(workOrderId),
    tick + rev,
  );
  const report = loaded.data;
  // What the technician has typed and not yet saved; null shows the saved notes.
  const [draft, setDraft] = useState<string | null>(null);
  const [status, setStatus] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [mode, setMode] = useState<"typed" | "drawn">("typed");
  const [name, setName] = useState("");
  const [drawn, setDrawn] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const notes = draft ?? report?.notes ?? "";

  if (!api?.getReport) return null;
  if (!report) {
    return (
      <section className="card" aria-labelledby="report-editor-title">
        <h3 id="report-editor-title">{r.title}</h3>
        {loaded.error ? (
          <p className="error" role="alert">
            {r.error}
          </p>
        ) : (
          <p className="muted" aria-busy="true">
            {r.loading}
          </p>
        )}
      </section>
    );
  }

  const signed = report.signoff !== null;
  const perKind = report.photo_limits.per_kind;

  async function run(action: () => Promise<unknown>, done?: string, clearDraft = false) {
    setBusy(true);
    setStatus(null);
    try {
      await action();
      setStatus(done ? { tone: "ok", text: done } : null);
      if (clearDraft) setDraft(null);
    } catch (err) {
      const stale = err instanceof ApiError && err.code === "STALE_VERSION";
      setStatus({
        tone: "error",
        text: stale
          ? r.stale
          : err instanceof ApiError && err.status === 409
            ? err.message
            : r.saveError,
      });
    } finally {
      setBusy(false);
      setRev((n) => n + 1);
    }
  }

  const count = (kind: Kind) => report.photos.filter((p) => p.kind === kind).length;
  const signature = mode === "typed" ? name.trim() : drawn;
  const canSign = name.trim().length >= 2 && !!signature && !busy;

  return (
    <section className="report-editor stack" aria-labelledby="report-editor-title">
      <h3 id="report-editor-title" className="rep-title">
        {r.title}
      </h3>

      <div className="rep-section">
        <label htmlFor="report-notes" className="rep-heading">
          {r.notesTitle}
        </label>
        <p className="muted rep-hint">{r.notesHint}</p>
        <textarea
          id="report-notes"
          rows={4}
          maxLength={2000}
          value={notes}
          disabled={signed}
          placeholder={r.notesPlaceholder}
          onChange={(event) => setDraft(event.target.value)}
        />
        {!signed && (
          <button
            type="button"
            className="rep-action"
            disabled={busy || notes === report.notes}
            onClick={() =>
              void run(
                () => api.saveReportNotes!(workOrderId, report.report_version, notes),
                r.notesSaved,
                true,
              )
            }
          >
            {r.notesSave}
          </button>
        )}
      </div>

      <div className="rep-section">
        <h4 className="rep-heading">{r.photosTitle}</h4>
        <div className="rep-photo-grid">
          {(["before", "after"] as const).map((kind) => {
            const label = kind === "before" ? r.before : r.after;
            return (
              <div key={kind} className="rep-photo-col">
                <strong className="rep-photo-label">
                  {label} <span className="muted">({r.photoCount(count(kind), perKind)})</span>
                </strong>
                <ul className="rep-photos">
                  {report.photos
                    .filter((p) => p.kind === kind)
                    .map((p) => (
                      <li key={p.id}>{p.url && <img src={p.url} alt={r.photoAlt(label)} />}</li>
                    ))}
                  {!signed && count(kind) < perKind && api.addReportPhoto && (
                    <li>
                      <label className="rep-add-photo">
                        <span aria-hidden="true" className="rep-add-plus">
                          +
                        </span>
                        {kind === "before" ? r.addBefore : r.addAfter}
                        <input
                          type="file"
                          accept="image/jpeg,image/png,image/webp"
                          capture="environment"
                          hidden
                          disabled={busy}
                          onChange={(event) => {
                            const file = event.target.files?.[0];
                            event.target.value = "";
                            if (!file) return;
                            if (file.size > report.photo_limits.max_bytes) {
                              setStatus({ tone: "error", text: r.saveError });
                              return;
                            }
                            void run(() => api.addReportPhoto!(workOrderId, kind, file));
                          }}
                        />
                      </label>
                    </li>
                  )}
                </ul>
              </div>
            );
          })}
        </div>
        {report.photos.length === 0 && signed && <p className="muted">{r.noPhotos}</p>}
      </div>

      <div className="rep-section">
        <h4 className="rep-heading">{r.signTitle}</h4>
        {signed ? (
          <>
            <p>{r.signedBy(report.signoff!.name, new Date(report.signoff!.at).toLocaleString())}</p>
            <p className="muted">{r.closedNote}</p>
          </>
        ) : (
          <>
            <p className="muted rep-hint">{r.signHint}</p>
            <label htmlFor="report-signer">{r.signName}</label>
            <input
              id="report-signer"
              value={name}
              maxLength={120}
              onChange={(event) => setName(event.target.value)}
            />
            <div className="rep-segment" role="group" aria-label={r.signTitle}>
              <button
                type="button"
                aria-pressed={mode === "typed"}
                onClick={() => setMode("typed")}
              >
                {r.signTyped}
              </button>
              <button
                type="button"
                aria-pressed={mode === "drawn"}
                onClick={() => setMode("drawn")}
              >
                {r.signDrawn}
              </button>
            </div>
            {mode === "drawn" && (
              <SignaturePad label={r.signDrawn} clearLabel={r.signClear} onChange={setDrawn} />
            )}
            <button
              type="button"
              className="rep-action"
              disabled={!canSign}
              onClick={() =>
                void run(
                  () =>
                    api.signOffReport!(workOrderId, report.report_version, {
                      name: name.trim(),
                      signature_kind: mode,
                      signature_data: signature!,
                    }),
                  r.signSave,
                )
              }
            >
              {r.signSave}
            </button>
          </>
        )}
      </div>
      {status && (
        <p
          className={status.tone === "error" ? "error" : "rep-status"}
          role={status.tone === "error" ? "alert" : "status"}
        >
          {status.text}
        </p>
      )}
    </section>
  );
}
