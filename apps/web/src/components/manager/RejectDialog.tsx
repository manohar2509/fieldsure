import { useState } from "react";
import type { Copy } from "../../core/copy";
import { Sheet } from "../ui/Sheet";
import { NOTE_MAX, rejectionNote } from "./managerModel";

// Why a request is turned down: four quick reasons and an optional line. The words go into the
// decision note, which the technician sees. Nothing is sent until the red button is pressed.
export function RejectDialog({
  copy,
  tech,
  busy,
  error,
  onBack,
  onConfirm,
}: {
  copy: Copy;
  tech: string;
  busy: boolean;
  error: string | null;
  onBack(): void;
  onConfirm(note: string): void;
}) {
  const [reason, setReason] = useState<string | null>(null);
  const [words, setWords] = useState("");
  return (
    <Sheet
      title={copy.mgrx.rejectTitle}
      closeLabel={copy.mgrx.back}
      onClose={onBack}
      className="mgr-dialog"
    >
      <p className="muted" data-static="true">
        {copy.mgrx.rejectSub(tech)}
      </p>
      <div
        className="mgr-reasons"
        role="group"
        aria-label={copy.mgrx.rejectTitle}
        data-static="true"
      >
        {copy.mgrx.rejectReasons.map((text) => (
          <button
            key={text}
            type="button"
            className={`mgr-reason${reason === text ? " on" : ""}`}
            aria-pressed={reason === text}
            onClick={() => setReason(reason === text ? null : text)}
          >
            {text}
          </button>
        ))}
      </div>
      <label className="note" data-static="true">
        {copy.mgrx.rejectLine}
        <input
          value={words}
          maxLength={NOTE_MAX}
          disabled={busy}
          onChange={(event) => setWords(event.target.value)}
        />
      </label>
      {error && (
        <p role="alert" className="error" data-static="true">
          {error}
        </p>
      )}
      <button
        type="button"
        className="stop primary"
        disabled={busy}
        data-static="true"
        onClick={() => onConfirm(rejectionNote(reason, words))}
      >
        {copy.mgrx.rejectConfirm}
      </button>
    </Sheet>
  );
}
