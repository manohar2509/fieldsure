import type { ReactNode } from "react";
import { copyFor, type Copy } from "../../core/copy";

// One headline figure with its label and one line of context. A figure the server could not
// compute is `null`: the tile says "Not available" and offers a retry. It never shows 0 for it.
export function StatTile({
  label,
  value,
  sub,
  tone = "plain",
  onRetry,
  copy = copyFor("en"),
  action,
  children,
}: {
  label: string;
  /** The figure, already formatted. `null` or `undefined` means the server had no figure. */
  value: ReactNode | null | undefined;
  sub?: ReactNode;
  tone?: "plain" | "warn" | "stop" | "ok";
  onRetry?(): void;
  copy?: Copy;
  /** A link that takes the person to the detail. It stretches over the whole tile. */
  action?: ReactNode;
  children?: ReactNode;
}) {
  const missing = value === null || value === undefined;
  return (
    <section className={`stat-tile stat-${tone}`} aria-label={label}>
      <p className="stat-label">{label}</p>
      {missing ? (
        <>
          <p className="stat-value stat-na">{copy.dash.notAvailable}</p>
          {onRetry && (
            <button type="button" className="stat-retry" onClick={onRetry}>
              {copy.dash.tryAgain}
            </button>
          )}
        </>
      ) : (
        <p className="stat-value">{value}</p>
      )}
      {!missing && sub && <p className="stat-sub">{sub}</p>}
      {!missing && children}
      {action && <p className="stat-action">{action}</p>}
    </section>
  );
}

// Shown when the whole dashboard could not be loaded (for example a 403). Live events and the
// rest of the page keep working.
export function DashError({ onRetry, copy = copyFor("en") }: { onRetry(): void; copy?: Copy }) {
  return (
    <div className="card dash-error" role="alert">
      <p>
        <strong>{copy.dash.notAvailable}.</strong> {copy.dash.loadFailed}
      </p>
      <button type="button" onClick={onRetry}>
        {copy.dash.tryAgain}
      </button>
    </div>
  );
}

// A card with a heading, used for each widget so every one has the same frame.
export function Widget({
  title,
  id,
  aside,
  children,
}: {
  title: string;
  id: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="card widget" aria-labelledby={id}>
      <div className="section-title">
        <h2 id={id}>{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}
