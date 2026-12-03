import type { Copy } from "../core/copy";

// The charge against the two limits, drawn. The server decides which limit is crossed; this only
// shows where the numbers sit. The reasons above it say in words which limit it is.
export function CapBar({
  copy,
  totalPaise,
  techCapPaise,
  clientCapPaise,
}: {
  copy: Copy;
  totalPaise: number;
  techCapPaise: number;
  clientCapPaise: number;
}) {
  const scale = Math.max(totalPaise, techCapPaise, clientCapPaise, 1) * 1.1;
  const at = (paise: number) => `${Math.min(100, (paise / scale) * 100)}%`;
  return (
    <div className="cap-bar" role="img" aria-label={copy.mgrCapBar}>
      <div className="cap-fill" style={{ width: at(totalPaise) }} />
      <span className="cap-mark" style={{ left: at(techCapPaise) }} title={copy.mgrTechMark} />
      <span
        className="cap-mark client"
        style={{ left: at(clientCapPaise) }}
        title={copy.mgrClientMark}
      />
    </div>
  );
}
