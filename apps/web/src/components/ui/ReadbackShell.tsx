import { useId, useState, type ReactNode } from "react";

export interface ReadbackLine {
  quantity: string;
  name: string;
  source?: string;
}

// The read-back, as a shell: props only. The server writes the words; the caller passes them
// through unchanged. The card never fades, collapses or moves while the window is open, and it
// has no entrance animation: the lines, the total and the tap button are there at the first
// frame. It leaves only when the caller stops rendering it, which is on a server event.
export function ReadbackCardShell({
  lines,
  total,
  phrase,
  phraseHint,
  phraseHintLang,
  ring,
  tapLabel,
  onTap,
  tapDisabled = false,
  showTap = true,
  heard,
  heardLabel,
}: {
  lines: ReadbackLine[];
  total: string;
  /** What to say, in the user's script, for example HAAN CONFIRM. */
  phrase: string;
  phraseHint?: string;
  /** The `lang` of the hint when it is in another script. */
  phraseHintLang?: string;
  /** The countdown ring (`ConfirmRing`) with its own label. */
  ring?: ReactNode;
  tapLabel: string;
  onTap(): void;
  tapDisabled?: boolean;
  /** False when the screen pins the same control in its action bar. */
  showTap?: boolean;
  /** What was said, shown inline when opened. */
  heard?: string[];
  heardLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  const heardId = useId();
  return (
    <section className="readback-shell" data-never-fade="true">
      <ul className="readback-lines">
        {lines.map((line, index) => (
          <li key={`${line.name}:${index}`}>
            <strong className="readback-qty">{line.quantity}</strong>
            <span className="readback-name">{line.name}</span>
            {line.source && <span className="readback-source muted">{line.source}</span>}
          </li>
        ))}
      </ul>
      <p className="readback-total">{total}</p>
      <div className="readback-say">
        <p className="readback-phrase">{phrase}</p>
        {phraseHint && (
          <p className="muted" lang={phraseHintLang}>
            {phraseHint}
          </p>
        )}
        {ring}
      </div>
      {showTap && (
        <button type="button" className="primary go" disabled={tapDisabled} onClick={onTap}>
          {tapLabel}
        </button>
      )}
      {heard && heard.length > 0 && heardLabel && (
        <div>
          <button
            type="button"
            className="quiet"
            aria-expanded={open}
            aria-controls={heardId}
            onClick={() => setOpen((value) => !value)}
          >
            {heardLabel}
          </button>
          {open && (
            <ul id={heardId} className="readback-heard">
              {heard.map((text, index) => (
                <li key={index}>{text}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
