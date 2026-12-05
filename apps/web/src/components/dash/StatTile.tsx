import type { ReactNode } from "react";
import { copyFor, type Copy } from "../../core/copy";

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
