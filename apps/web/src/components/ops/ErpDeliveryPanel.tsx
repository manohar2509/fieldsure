import { useCallback, useEffect, useState } from "react";
import { ApiError, type Api, type ErpDelivery } from "../../core/api";
import { useCopy } from "../../copy";
import { Chip } from "../ui/Chip";

// The failed or stuck office system deliveries of one job, for Ops. A failed row can be sent
// again; any other row is shown only so the reason is visible. Nothing here is for managers or
// technicians: the route refuses them.
export function ErpDeliveryPanel({
  api,
  workOrderId,
  tick,
  onChanged,
}: {
  api: Api;
  workOrderId: string;
  tick: number;
  onChanged(): void;
}) {
  const words = useCopy().erpDelivery;
  const [rows, setRows] = useState<ErpDelivery[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const [asking, setAsking] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    if (!api.listErpDeliveries) return;
    let active = true;
    api
      .listErpDeliveries("all", 200)
      .then((all) => {
        if (!active) return;
        setRows(all.filter((row) => row.work_order_id === workOrderId));
        setLoadFailed(false);
      })
      .catch(() => active && setLoadFailed(true));
    return () => {
      active = false;
    };
  }, [api, workOrderId, tick, reload]);

  const retry = useCallback(
    async (eventId: string) => {
      if (!api.retryErpDelivery) return;
      setSaving(true);
      setMessage(null);
      try {
        await api.retryErpDelivery(eventId);
        setMessage({ text: words.done, error: false });
      } catch (err) {
        const status = err instanceof ApiError ? err.status : 0;
        const text =
          status === 409
            ? words.notFailed
            : status === 404
              ? words.notFound
              : status === 403
                ? words.forbidden
                : words.failed;
        setMessage({ text, error: true });
      } finally {
        setSaving(false);
        setAsking(null);
        setReload((n) => n + 1);
        onChanged();
      }
    },
    [api, onChanged, words],
  );

  if (!api.listErpDeliveries) return null;
  if (rows.length === 0 && !loadFailed && !message) return null;
  return (
    <section className="card" aria-label={words.heading}>
      <div className="section-title">
        <h2>{words.heading}</h2>
      </div>
      {loadFailed && (
        <p className="error" role="alert">
          {words.loadFailed}
        </p>
      )}
      {rows.map((row) => (
        <div key={row.event_id} className="stack">
          <p>
            <Chip tone={row.status === "FAILED" ? "stop" : "warn"}>
              {words.status[row.status as keyof typeof words.status] ?? row.status}
            </Chip>{" "}
            {words.kind} {row.seq}, {row.kind}. {words.tries(row.attempts)}.
          </p>
          {row.last_error && (
            <p>
              <strong>{words.lastError}:</strong> {row.last_error}
            </p>
          )}
          {row.status === "FAILED" && row.kind === "authorise" && (
            <p>{words.refusedNext}</p>
          )}
          {row.blocked_after > 0 && <p className="muted">{words.blocked(row.blocked_after)}</p>}
          {row.status === "FAILED" &&
            (asking === row.event_id ? (
              <div className="row">
                <p>{words.confirmText}</p>
                <button type="button" disabled={saving} onClick={() => void retry(row.event_id)}>
                  {saving ? words.saving : words.confirmYes}
                </button>
                <button type="button" disabled={saving} onClick={() => setAsking(null)}>
                  {words.cancel}
                </button>
              </div>
            ) : (
              <button type="button" disabled={saving} onClick={() => setAsking(row.event_id)}>
                {words.retry}
              </button>
            ))}
        </div>
      ))}
      {message && (
        <p className={message.error ? "error" : "muted"} role={message.error ? "alert" : "status"}>
          {message.text}
        </p>
      )}
    </section>
  );
}
