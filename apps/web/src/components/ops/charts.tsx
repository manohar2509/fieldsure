import type { ReactNode } from "react";
import { share } from "../../core/insights";

export type Fill = "go" | "warn" | "stop" | "accent" | "muted" | "line";

export interface Part {
  label: string;
  value: number;
  fill: Fill;
}

// A chart is a figure: the sentence is its caption, the drawing is for the eye only, and the same
// numbers are in a table for a screen reader.
export function ChartFigure({
  sentence,
  head,
  rows,
  children,
}: {
  sentence: string;
  head: string[];
  rows: (string | number)[][];
  children: ReactNode;
}) {
  return (
    <figure className="chart">
      <figcaption className="chart-sentence">{sentence}</figcaption>
      <div className="chart-art" aria-hidden="true">
        {children}
      </div>
      <div className="visually-hidden">
        <table>
          <thead>
            <tr>
              {head.map((cell) => (
                <th key={cell} scope="col">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={r}>
                {row.map((cell, i) => (
                  <td key={i}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}

// Parts of one whole in one bar, with a legend that carries the numbers.
export function StackedBar({ parts, thin }: { parts: Part[]; thin?: boolean }) {
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  return (
    <>
      <div className={`stack-bar${thin ? " thin" : ""}`}>
        {parts
          .filter((part) => part.value > 0)
          .map((part) => (
            <span
              key={part.label}
              className={`fill-${part.fill}`}
              style={{ width: `${share(part.value, total)}%` }}
            />
          ))}
      </div>
      {!thin && (
        <ul className="chart-legend">
          {parts.map((part) => (
            <li key={part.label}>
              <span className={`swatch fill-${part.fill}`} />
              {part.label}
              <span className="num">{part.value}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export interface BarItem {
  key: string;
  label: ReactNode;
  value: number;
  text: string;
  fill: Fill;
  note?: string;
  // Its own full-bar value, when the bars are not on one scale (parts counted in grams and pieces).
  of?: number;
}

// One row per item: a label, a bar on a common scale, and the figure as words.
export function HBars({
  items,
  max,
  compact,
}: {
  items: BarItem[];
  max?: number;
  compact?: boolean;
}) {
  const scale = max ?? Math.max(0, ...items.map((item) => item.value));
  return (
    <ul className={`hbars${compact ? " compact" : ""}`}>
      {items.map((item) => (
        <li key={item.key}>
          <span className="hbar-label">
            {item.label}
            {item.note && <small className="muted">{item.note}</small>}
          </span>
          <span className="hbar-track">
            <span
              className={`fill-${item.fill}`}
              style={{
                width: `${item.value > 0 ? Math.max(share(item.value, item.of ?? scale), 2) : 0}%`,
              }}
            />
          </span>
          <span className="hbar-value tnum">{item.text}</span>
        </li>
      ))}
    </ul>
  );
}

// A median and the slowest tenth as two markers on one scale.
export function RangeBar({
  median,
  slow,
  max,
  medianText,
  slowText,
}: {
  median: number;
  slow: number | null;
  max: number;
  medianText: string;
  slowText: string | null;
}) {
  return (
    <div className="range">
      <div className="range-track">
        {slow !== null && (
          <span
            className="range-span"
            style={{ left: `${share(median, max)}%`, width: `${share(slow - median, max)}%` }}
          />
        )}
        <span className="range-mark fill-accent" style={{ left: `${share(median, max)}%` }} />
        {slow !== null && (
          <span className="range-mark fill-warn" style={{ left: `${share(slow, max)}%` }} />
        )}
      </div>
      <p className="range-keys">
        <span>
          <span className="swatch fill-accent" /> Median {medianText}
        </span>
        {slowText && (
          <span>
            <span className="swatch fill-warn" /> Slowest 1 in 10 {slowText}
          </span>
        )}
      </p>
    </div>
  );
}

// A ring split into parts. The centre carries one number.
export function Donut({
  parts,
  centre,
  caption,
}: {
  parts: Part[];
  centre: string;
  caption: string;
}) {
  const total = parts.reduce((sum, part) => sum + part.value, 0);
  const arcs = parts
    .filter((part) => part.value > 0)
    .map((part, i, all) => ({
      part,
      length: share(part.value, total),
      start: all.slice(0, i).reduce((sum, other) => sum + share(other.value, total), 0),
    }));
  return (
    <div className="donut">
      <svg viewBox="0 0 36 36" className="donut-ring">
        <circle cx="18" cy="18" r="15.9155" className="donut-track" />
        {arcs.map(({ part, length, start }) => (
          <circle
            key={part.label}
            cx="18"
            cy="18"
            r="15.9155"
            className={`donut-part fill-${part.fill}`}
            strokeDasharray={`${length} ${100 - length}`}
            strokeDashoffset={-start}
          />
        ))}
      </svg>
      <p className="donut-centre">
        <strong className="tnum">{centre}</strong>
        <span className="muted">{caption}</span>
      </p>
      <ul className="chart-legend">
        {parts.map((part) => (
          <li key={part.label}>
            <span className={`swatch fill-${part.fill}`} />
            {part.label}
            <span className="num">{part.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// One dot for each time a part was replaced.
export function Dots({ times, fill }: { times: number; fill: Fill }) {
  return (
    <span className="dots">
      {Array.from({ length: Math.min(times, 12) }, (_, i) => (
        <span key={i} className={`dot-mark fill-${fill}`} />
      ))}
    </span>
  );
}
