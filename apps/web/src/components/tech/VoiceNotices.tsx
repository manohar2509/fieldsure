import type { Copy } from "../../core/copy";
import { markNumbers, refusalView } from "../../core/refusals";

// What the server refused a moment ago, in words the technician can act on. "Not sure" shows the
// words that were heard with the numbers in bold, so a wrong number is easy to spot. A blocked
// case says why in one line. Nothing here comes from text the model wrote.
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
      <p className="banner" role="status">
        {copy.blocked[view.key]}
      </p>
    );
  }
  return (
    <div className="banner not-sure" role="status">
      <strong>
        <span aria-hidden="true">? </span>
        {copy.notSureTitle}
      </strong>
      {refusal.heard && (
        <p className="heard">
          {copy.notSureHeard}{" "}
          <q>
            {markNumbers(refusal.heard).map((part, i) =>
              part.number ? <b key={i}>{part.text}</b> : <span key={i}>{part.text}</span>,
            )}
          </q>
        </p>
      )}
      <p>{copy.notSureAsk}</p>
    </div>
  );
}
