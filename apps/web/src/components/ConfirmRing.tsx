// The seconds left in the confirmation window as a ring and a number. The number is hidden from
// screen readers; the live region says the time left only when it first shows and at five seconds.

import type { Copy } from "../core/copy";

export const WINDOW_SECONDS = 30;

export function ConfirmRing({
  secondsLeft,
  copy,
  armed,
}: {
  secondsLeft: number;
  copy: Copy;
  armed: boolean;
}) {
  const radius = 26;
  const circumference = 2 * Math.PI * radius;
  const fraction = Math.max(0, Math.min(1, secondsLeft / WINDOW_SECONDS));
  const low = secondsLeft <= 5;
  const announce = secondsLeft === 5 || secondsLeft >= WINDOW_SECONDS - 1;
  return (
    <div className={`ring ${low ? "low" : ""} ${armed ? "armed" : ""}`}>
      <svg viewBox="0 0 64 64" width="64" height="64" aria-hidden="true">
        <circle cx="32" cy="32" r={radius} className="ring-track" />
        <circle
          cx="32"
          cy="32"
          r={radius}
          className="ring-fill"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - fraction)}
        />
      </svg>
      <span className="ring-number" aria-hidden="true">
        {secondsLeft}
      </span>
      <span className="visually-hidden" role="status">
        {announce ? copy.secondsLeft(secondsLeft) : ""}
      </span>
    </div>
  );
}
