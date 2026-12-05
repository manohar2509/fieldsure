export interface LimitMark {
  /** The word for the mark, for example "Your limit". */
  label: string;
  paise: number;
}

// The amount against one or more limits, drawn. The server decides whether a limit is crossed;
// this only shows where the numbers sit. Each mark is labelled in words with its amount, next to
// the mark and not in a legend below. The part above the lowest mark is hatched and red, so it
// reads without colour. Money is integer paise; `format` turns it into text for display.
export function LimitMeter({
  totalPaise,
  totalLabel,
  marks,
  format,
}: {
  totalPaise: number;
  totalLabel: string;
  marks: LimitMark[];
  format(paise: number): string;
}) {
  const scale = Math.max(totalPaise, ...marks.map((mark) => mark.paise), 1) * 1.1;
  const pct = (paise: number) => Math.min(100, (paise / scale) * 100);
  const lowest = marks.length ? Math.min(...marks.map((mark) => mark.paise)) : null;
  const overFrom = lowest !== null && totalPaise > lowest ? lowest : null;
  const summary = [
    `${totalLabel} ${format(totalPaise)}`,
    ...marks.map((mark) => `${mark.label} ${format(mark.paise)}`),
  ].join(", ");
  return (
    <div className="limit-meter" role="img" aria-label={summary}>
      <div className="limit-labels" aria-hidden="true">
        {marks.map((mark, index) => (
          <span
            key={`${mark.label}:${index}`}
            className={`limit-label${pct(mark.paise) > 60 ? " limit-label-end" : ""}`}
            style={{ left: `${pct(mark.paise)}%`, top: `${index * 1.25}rem` }}
          >
            {mark.label} {format(mark.paise)}
          </span>
        ))}
      </div>
      <div
        className="limit-track"
        aria-hidden="true"
        style={{ marginTop: `${Math.max(1, marks.length) * 1.25 + 0.25}rem` }}
      >
        <div className="limit-fill" style={{ width: `${pct(totalPaise)}%` }} />
        {overFrom !== null && (
          <div
            className="limit-over"
            data-over="true"
            style={{ left: `${pct(overFrom)}%`, width: `${pct(totalPaise) - pct(overFrom)}%` }}
          />
        )}
        {marks.map((mark, index) => (
          <span
            key={`${mark.label}:${index}`}
            className="limit-mark"
            style={{ left: `${pct(mark.paise)}%` }}
          />
        ))}
      </div>
      <p className="limit-total" aria-hidden="true">
        {totalLabel} <strong>{format(totalPaise)}</strong>
      </p>
    </div>
  );
}
