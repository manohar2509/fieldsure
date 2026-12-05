import type { Copy } from "../../core/copy";
import { markNumbers, refusalView } from "../../core/refusals";
import { clockOf } from "../../core/techTimeline";
import { Chip } from "../ui/Chip";
import { Icon } from "../ui/Icon";

// What the server refused a moment ago, in words the technician can act on. "Not sure" shows the
// words that were heard with the numbers marked, so a wrong number is easy to spot. A blocked
// case says why in one line and that nothing was saved. Nothing here comes from text the model
// wrote.
export function VoiceNotices({
  refusal,
  copy,
}: {
  refusal: { code: string; heard: string } | null;
  copy: Copy;
}) {
  const view = refusal ? refusalView(refusal.code) : null;
  if (!refusal || !view) return null;
  if (view.kind === "blocked") {
    return (
      <div className="notice notice-stop" role="status">
        <span className="notice-icon" aria-hidden="true">
          <Icon name="warning" size={22} />
        </span>
        <div>
          <strong>{copy.job.blockedTitle}</strong>
          <p>{copy.blocked[view.key]}</p>
          <p className="muted">{copy.job.blockedNext}</p>
        </div>
      </div>
    );
  }
  return (
    <div className="notice notice-warn not-sure" role="status">
      <span className="notice-icon" aria-hidden="true">
        <Icon name="warning" size={22} />
      </span>
      <div>
        <strong>{copy.notSureTitle}</strong>
        {refusal.heard && (
          <p className="heard">
            {copy.notSureHeard}{" "}
            <q>
              {markNumbers(refusal.heard).map((part, i) =>
                part.number ? <b key={i}>{part.text}</b> : <span key={i}>{part.text}</span>,
              )}
            </q>{" "}
            <Chip tone="warn">{copy.job.checkNumber}</Chip>
          </p>
        )}
        <p>{copy.notSureAsk}</p>
      </div>
    </div>
  );
}

// The last thing the technician said, as the screen has it. A plain card; the uncertain case is
// the notice above.
export function HeardLine({ text, copy, at }: { text: string; copy: Copy; at?: number | null }) {
  if (!text) return null;
  return (
    <section className="heard-card" aria-label={copy.job.heardTitle}>
      <p className="lbl">
        {copy.job.heardTitle}
        {at != null && <time className="heard-time"> · {clockOf(at)}</time>}
      </p>
      <p className="heard-text">&ldquo;{text}&rdquo;</p>
    </section>
  );
}
