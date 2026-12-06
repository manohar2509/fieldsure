import { useCallback, useEffect, useState } from "react";
import { ApiError, type Api, type InvoiceReview } from "../../core/api";
import { formatRupees } from "../../core/money";
import { useCopy } from "../../copy";
import { Chip } from "../ui/Chip";

const GSTIN = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

// Invoices the office system holds as drafts. Ops checks the amounts, the GST line and the GSTIN,
// then submits. Only Ops has this: the routes refuse managers and technicians.
export function InvoiceReviewPanel({
  api,
  tick,
  onChanged,
}: {
  api: Api;
  tick: number;
  onChanged(): void;
}) {
  const words = useCopy().invoice;
  const [rows, setRows] = useState<InvoiceReview[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const [reload, setReload] = useState(0);
  const [editing, setEditing] = useState<string | null>(null);
  const [gstin, setGstin] = useState("");
  const [place, setPlace] = useState("");

  useEffect(() => {
    if (!api.listInvoices) return;
    let active = true;
    api
      .listInvoices("draft_pending_review", 50)
      .then((list) => {
        if (!active) return;
        setRows(Array.isArray(list) ? list : []);
        setLoadFailed(false);
      })
      .catch(() => active && setLoadFailed(true));
    return () => {
      active = false;
    };
  }, [api, tick, reload]);

  const submit = useCallback(
    async (workOrderId: string) => {
      if (!api.submitInvoice) return;
      setBusy(workOrderId);
      setMessage(null);
      try {
        await api.submitInvoice(workOrderId);
        setMessage({ text: words.submitted, error: false });
        setReload((n) => n + 1);
        onChanged();
      } catch (err) {
        const forbidden = err instanceof ApiError && err.status === 403;
        setMessage({ text: forbidden ? words.submitForbidden : words.submitFailed, error: true });
      } finally {
        setBusy(null);
      }
    },
    [api, onChanged, words],
  );

  const save = useCallback(
    async (clientId: string) => {
      if (!api.setClientTax) return;
      const clean = gstin.trim().toUpperCase();
      if (clean !== "" && !GSTIN.test(clean)) {
        setMessage({ text: words.badGstin, error: true });
        return;
      }
      setBusy(clientId);
      setMessage(null);
      try {
        await api.setClientTax(clientId, {
          gstin: clean === "" ? null : clean,
          place_of_supply: place.trim() === "" ? null : place.trim(),
        });
        setMessage({ text: words.saved, error: false });
        setEditing(null);
      } catch {
        setMessage({ text: words.saveFailed, error: true });
      } finally {
        setBusy(null);
      }
    },
    [api, gstin, place, words],
  );

  if (!api.listInvoices) return null;
  return (
    <section className="card" aria-labelledby="invoice-review-heading">
      <h3 id="invoice-review-heading">{words.reviewTitle}</h3>
      <p className="muted">{words.reviewHint}</p>
      {loadFailed && (
        <p className="error" role="alert">
          {words.loadFailed}
        </p>
      )}
      {rows && rows.length === 0 && !loadFailed && <p>{words.reviewEmpty}</p>}
      <ul className="plain-list">
        {(rows ?? []).map((row) => (
          <li key={row.work_order_id}>
            <strong>{row.work_order_id}</strong> · {row.client_name}{" "}
            <Chip tone="warn">
              {(words.state as Record<string, string>)[row.state] ?? row.state}
            </Chip>
            <dl className="facts">
              <dt>{words.subtotal}</dt>
              <dd className="money">{formatRupees(row.subtotal_paise)}</dd>
              <dt>{words.gst(String((row.tax_rate_bp / 100).toFixed(2).replace(/\.?0+$/, "")))}</dt>
              <dd className="money">{formatRupees(row.tax_paise)}</dd>
              <dt>{words.total}</dt>
              <dd className="money">{formatRupees(row.total_paise)}</dd>
              <dt>{words.gstin}</dt>
              <dd>{row.gstin ?? words.noGstin}</dd>
              {row.place_of_supply && (
                <>
                  <dt>{words.placeOfSupply}</dt>
                  <dd>{row.place_of_supply}</dd>
                </>
              )}
            </dl>
            {api.submitInvoice && (
              <button
                type="button"
                className="sm"
                disabled={busy === row.work_order_id}
                onClick={() => submit(row.work_order_id)}
              >
                {busy === row.work_order_id ? words.submitting : words.submit}
              </button>
            )}{" "}
            {api.setClientTax && (
              <button
                type="button"
                className="sm"
                onClick={() => {
                  setEditing(editing === row.client_id ? null : row.client_id);
                  setGstin(row.gstin ?? "");
                  setPlace(row.place_of_supply ?? "");
                }}
              >
                {words.clientTax}
              </button>
            )}
            {editing === row.client_id && (
              <div>
                <p className="muted">{words.clientTaxHint}</p>
                <label>
                  {words.gstinLabel}
                  <input
                    value={gstin}
                    maxLength={15}
                    onChange={(event) => setGstin(event.target.value)}
                  />
                </label>
                <label>
                  {words.placeLabel}
                  <input
                    value={place}
                    maxLength={60}
                    onChange={(event) => setPlace(event.target.value)}
                  />
                </label>
                <button
                  type="button"
                  className="sm"
                  disabled={busy === row.client_id}
                  onClick={() => save(row.client_id)}
                >
                  {words.save}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {message && (
        <p className={message.error ? "error" : "muted"} role={message.error ? "alert" : "status"}>
          {message.text}
        </p>
      )}
    </section>
  );
}
