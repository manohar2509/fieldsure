import type { InvoiceView } from "../core/api";
import { formatRupees } from "../core/money";
import { useCopy } from "../copy";
import { Chip, type Tone } from "./ui/Chip";

const TONE: Record<string, Tone> = {
  not_invoiced: "neutral",
  draft_pending_review: "warn",
  invoiced: "info",
  paid: "ok",
  overdue: "stop",
};

// The invoice state of a completed job and, once the invoice exists, its amounts with the GST on
// its own line. Read only: the state comes from the office system, nobody types it here.
export function InvoiceStatus({ invoice }: { invoice: InvoiceView | null | undefined }) {
  const words = useCopy().invoice;
  if (!invoice) return null;
  const state = words.state as Record<string, string>;
  return (
    <section aria-labelledby="invoice-status-heading">
      <h4 id="invoice-status-heading">{words.title}</h4>
      <p>
        <Chip tone={TONE[invoice.state] ?? "neutral"}>{state[invoice.state] ?? invoice.state}</Chip>
      </p>
      {invoice.total_paise != null && invoice.subtotal_paise != null && (
        <dl className="facts">
          <dt>{words.subtotal}</dt>
          <dd className="money">{formatRupees(invoice.subtotal_paise)}</dd>
          <dt>
            {words.gst(String(((invoice.tax_rate_bp ?? 0) / 100).toFixed(2).replace(/\.?0+$/, "")))}
          </dt>
          <dd className="money">{formatRupees(invoice.tax_paise ?? 0)}</dd>
          <dt>{words.total}</dt>
          <dd className="money">{formatRupees(invoice.total_paise)}</dd>
          <dt>{words.gstin}</dt>
          <dd>{invoice.gstin ?? words.noGstin}</dd>
          {invoice.place_of_supply && (
            <>
              <dt>{words.placeOfSupply}</dt>
              <dd>{invoice.place_of_supply}</dd>
            </>
          )}
        </dl>
      )}
    </section>
  );
}
