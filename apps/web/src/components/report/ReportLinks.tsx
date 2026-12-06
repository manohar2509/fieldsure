import { useState } from "react";
import type { Api } from "../../core/api";
import type { Copy } from "../../core/copy";
import { formatStamp } from "../../core/jobInfo";
import { useResource } from "../../hooks";

// Ops makes and withdraws the customer link. The token is shown once, right after it is made;
// the server keeps only a hash, so a lost link is withdrawn and a new one made.
export function ReportLinks({
  copy,
  api,
  workOrderId,
  tick,
}: {
  copy: Copy;
  api: Api;
  workOrderId: string;
  tick: number;
}) {
  const r = copy.report;
  const [rev, setRev] = useState(0);
  const [hours, setHours] = useState(72);
  const [fresh, setFresh] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loaded = useResource(
    api.listReportLinks ? `report-links:${workOrderId}` : null,
    () => api.listReportLinks!(workOrderId),
    tick + rev,
  );
  const links = loaded.data?.links ?? [];

  async function act(action: () => Promise<void>) {
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : r.saveError);
    }
    setRev((n) => n + 1);
  }

  return (
    <section className="card" aria-labelledby={`links-${workOrderId}`}>
      <h3 id={`links-${workOrderId}`}>{r.linksTitle}</h3>
      <div className="row">
        <label htmlFor={`link-hours-${workOrderId}`}>{r.linkHours}</label>
        <input
          id={`link-hours-${workOrderId}`}
          type="number"
          min={1}
          max={720}
          value={hours}
          onChange={(event) => setHours(Number(event.target.value))}
        />
        <button
          type="button"
          onClick={() =>
            void act(async () => {
              const made = await api.createReportLink!(workOrderId, hours);
              setCopied(false);
              setFresh(`${window.location.origin}/r/${made.token}`);
            })
          }
        >
          {r.linkMake}
        </button>
      </div>
      {fresh && (
        <div role="status">
          <p>{r.linkOnce}</p>
          <code className="report-link-url">{fresh}</code>
          <button
            type="button"
            className="sm"
            onClick={() => {
              void navigator.clipboard?.writeText(fresh);
              setCopied(true);
            }}
          >
            {copied ? r.linkCopied : r.linkCopy}
          </button>
        </div>
      )}
      {links.length === 0 && <p className="muted">{r.linkNone}</p>}
      <ul>
        {links.map((link) => (
          <li key={link.link_id} className="row">
            <span>{link.active ? r.linkActive : r.linkEnded}</span>
            <span className="muted">{r.linkExpires(formatStamp(link.expires_at) ?? "")}</span>
            {link.active && (
              <button
                type="button"
                className="sm"
                onClick={() =>
                  void act(() =>
                    api.revokeReportLink!(workOrderId, link.link_id).then(() => undefined),
                  )
                }
              >
                {r.linkRevoke}
              </button>
            )}
          </li>
        ))}
      </ul>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
