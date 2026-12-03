import { useEffect, useState } from "react";
import type { DraftView } from "../core/api";
import { ApiError } from "../core/api";
import { useServices } from "../services";

export function ReadbackCard({
  draft,
  connected,
  onConfirmed,
}: {
  draft: DraftView;
  connected: boolean;
  onConfirmed: () => void;
}) {
  const services = useServices();
  const window = draft.confirmation;
  const [now, setNow] = useState(Date.now);
  const [busy, setBusy] = useState(false);
  const [consumed, setConsumed] = useState(false);
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  if (!window || !["READING_BACK", "AWAITING_CONFIRMATION"].includes(draft.phase)) return null;
  const matches =
    window.version === draft.version && window.canonical_hash === draft.canonical_hash;
  const expiry = Date.parse(window.expires_at);
  const expired = !Number.isFinite(expiry) || now >= expiry;
  const ready =
    matches && !expired && !invalid && !consumed && ["opened", "armed"].includes(window.state);

  async function confirm() {
    if (!services || !ready || !connected || busy) return;
    setBusy(true);
    setError(null);
    try {
      await services.api.confirm(draft.draft_id, {
        version: draft.version,
        hash: draft.canonical_hash,
      });
      setConsumed(true);
      onConfirmed();
    } catch (cause) {
      if (
        cause instanceof ApiError &&
        [
          "STALE_VERSION",
          "APPROVAL_MISMATCH",
          "CONFIRMATION_REQUIRED",
          "CONFIRMATION_EXPIRED",
          "ILLEGAL_STATE",
          "OVER_RELEASE",
          "OPERATION_CONFLICT",
        ].includes(cause.code ?? "")
      )
        setInvalid(true);
      setError(cause instanceof Error ? cause.message : "Confirmation did not go through.");
      onConfirmed();
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="readback-heading">
      <h3 id="readback-heading">
        {draft.kind === "cancel"
          ? "Review cancellation before confirming"
          : "Review before confirming"}
      </h3>
      <p>{window.readback_text}</p>
      <p role="status">
        {consumed
          ? "Confirmation saved. Loading the receipt."
          : !ready
            ? "This confirmation is closed or expired. Request a fresh read-back."
            : window.state === "armed"
              ? "Ready for a fresh confirmation."
              : "Reading back. You can review this card and confirm by tapping."}
      </p>
      {!connected && <p className="error">Waiting for live updates to reconnect.</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="button" disabled={!ready || !connected || busy} onClick={() => void confirm()}>
        {busy ? "Confirming…" : `Confirm version ${draft.version}`}
      </button>
    </section>
  );
}
