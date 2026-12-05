import { useEffect, useRef, useState } from "react";
import type { DraftView, JobContext } from "../core/api";
import { ApiError } from "../core/api";
import { LANG_ATTR } from "../core/copy";
import { toDraftModel } from "../core/draftModel";
import { tickDue } from "../core/cues";
import { warehouseKinds } from "../core/techStage";
import { useCopy, useLang } from "../copy";
import { useServices } from "../services";
import { ConfirmRing } from "./ConfirmRing";
import { ActionBar } from "./tech/ActionBar";
import { Basket, moneyText, sourceText } from "./tech/Basket";
import { ReadbackCardShell } from "./ui/ReadbackShell";

// A refusal after which the window can never be used again.
const CLOSING_CODES = [
  "STALE_VERSION",
  "APPROVAL_MISMATCH",
  "CONFIRMATION_REQUIRED",
  "CONFIRMATION_EXPIRED",
  "ILLEGAL_STATE",
  "OVER_RELEASE",
  "OPERATION_CONFLICT",
];
const TIME_CODES = ["CONFIRMATION_REQUIRED", "CONFIRMATION_EXPIRED"];

// The decision screen: what the server read out, the words to say, the time left, and the one
// button that confirms by tap. The button is enabled only for an open window that belongs to the
// version and hash on screen. It still sends that version and hash, which the technician never
// sees. Confirming is never done for the person.
export function ReadbackCard({
  draft,
  connected,
  onConfirmed,
  context = null,
  onTick,
}: {
  draft: DraftView;
  connected: boolean;
  onConfirmed: () => void;
  context?: JobContext | null;
  onTick?: () => void;
}) {
  const services = useServices();
  const copy = useCopy();
  const lang = useLang();
  const window = draft.confirmation;
  const [now, setNow] = useState(Date.now);
  const [busy, setBusy] = useState(false);
  const [consumed, setConsumed] = useState(false);
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const tick = useRef(onTick);
  useEffect(() => {
    tick.current = onTick;
  });
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  const model = toDraftModel(draft);
  const expiry = window ? Date.parse(window.expires_at) : Number.NaN;
  const expired = !Number.isFinite(expiry) || now >= expiry;
  const secondsLeft = expired ? 0 : Math.ceil((expiry - now) / 1000);
  const open = !!window && ["opened", "armed"].includes(window.state);
  const matches =
    !!window && window.version === draft.version && window.canonical_hash === draft.canonical_hash;
  const ready = matches && !expired && !invalid && !consumed && open;
  const armed = ready && window?.state === "armed";

  useEffect(() => {
    if (armed && tickDue(true, secondsLeft)) tick.current?.();
  }, [armed, secondsLeft]);

  if (!window || !["READING_BACK", "AWAITING_CONFIRMATION"].includes(draft.phase)) return null;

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
      const code = cause instanceof ApiError ? (cause.code ?? "") : "";
      if (CLOSING_CODES.includes(code)) setInvalid(true);
      setError(
        TIME_CODES.includes(code)
          ? copy.readbackClosed
          : CLOSING_CODES.includes(code)
            ? copy.confirmChanged
            : copy.confirmFailed,
      );
      onConfirmed();
    } finally {
      setBusy(false);
    }
  }

  const cancel = draft.kind === "cancel";
  const status = consumed
    ? copy.confirmSaved
    : ready
      ? armed
        ? ""
        : copy.listenWait
      : expired
        ? copy.expired
        : copy.readbackClosed;

  return (
    <>
      <div className="tech-scroll" data-never-fade="true">
        <h2 className={cancel ? "cancel-head" : ""}>
          {cancel && <span aria-hidden="true">⚠ </span>}
          {cancel ? copy.cancelHeading : copy.listenAndLook}
        </h2>
        {ready ? (
          <div className={`phrase readback-frame ${armed ? "lit" : ""}`}>
            <ReadbackCardShell
              lines={model.lines.map((line) => {
                const source = line.warehouseId
                  ? sourceText(copy, warehouseKinds(context)[line.warehouseId])
                  : "";
                return {
                  quantity: line.qtyText,
                  name: line.name,
                  source: [moneyText(copy, line, cancel), source].filter(Boolean).join(" · "),
                };
              })}
              total={
                cancel ? copy.cancelLine(model.totalShort) : copy.customerTotal(model.totalShort)
              }
              phrase={`\u201c${copy.phrase}\u201d`}
              phraseHint={copy.phraseScript || undefined}
              phraseHintLang={copy.phraseLang}
              ring={
                <div className="ring-wrap">
                  <ConfirmRing secondsLeft={secondsLeft} copy={copy} armed={armed} />
                  <span className="ring-label">{copy.job.secLeft}</span>
                </div>
              }
              tapLabel={cancel ? copy.cancelButton : copy.confirm}
              onTap={() => void confirm()}
              showTap={false}
            />
          </div>
        ) : (
          <Basket draft={model} kinds={warehouseKinds(context)} copy={copy} />
        )}
        {!cancel && <p className="muted">{copy.repairNotDone}</p>}
        <details className="readout">
          <summary>{copy.readbackHeading}</summary>
          <p lang={LANG_ATTR[lang]}>{window.readback_text}</p>
        </details>
        <p role="status" className={expired && !consumed ? "error" : "muted"}>
          {status}
        </p>
        {!connected && <p className="error">{copy.waitingConnection}</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
      <ActionBar>
        <button
          type="button"
          className={`primary ${cancel ? "stop" : "go"} ${ready && !armed ? "outlined" : ""}`}
          disabled={!ready || !connected || busy}
          onClick={() => void confirm()}
        >
          {busy ? copy.confirming : cancel ? copy.cancelButton : copy.confirm}
        </button>
      </ActionBar>
    </>
  );
}
