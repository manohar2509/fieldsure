import { useEffect, useState } from "react";
import type { Copy } from "../core/copy";
import { LiveState, type LiveStateName } from "./ui/LiveState";

// Made-up data only. The card is labelled "Example, not live" and nothing in it is read from the
// server.
const UTTERANCE = "do pressure sensor badlo, aur 2 kilo R410A gas".split(" ");

interface Row {
  tone: "ok" | "warn" | "stop";
  mark: string;
  text: string;
  sub?: string;
  time: string;
}

const ROWS: Row[] = [
  { tone: "ok", mark: "✓", text: "Heard: pressure transducer, 2 kg R410A", time: "0:02" },
  { tone: "ok", mark: "✓", text: "Part found: Pressure transducer PT-01", time: "0:03" },
  { tone: "ok", mark: "✓", text: "Covered by contract", time: "0:03" },
  {
    tone: "warn",
    mark: "!",
    text: "This part was replaced recently",
    sub: "Needs a manager",
    time: "0:04",
  },
  { tone: "ok", mark: "✓", text: "R410A on van V-17, 2 kg free", time: "0:05" },
  {
    tone: "stop",
    mark: "!",
    text: "More than your limit of ₹3,000",
    sub: "Customer pays ₹6,400",
    time: "0:05",
  },
  { tone: "ok", mark: "…", text: "Sent to Priya", sub: "Waiting", time: "0:06" },
];

const START_MS = 1900;
const WORD_MS = 150;
const ROW_MS = 900;

interface Progress {
  state: LiveStateName;
  words: number;
  rows: number;
}

const FINAL: Progress = { state: "waiting", words: UTTERANCE.length, rows: ROWS.length };

// The product loop in one small card: listening, the heard words, checking, five or six steps,
// then "Manager is looking". With `instant` (reduced motion, or the page was seen this session)
// it starts at the end and sets no timers. Timers are cleared when the card goes away or replays.
export function FirstPageExample({ copy, instant }: { copy: Copy; instant: boolean }) {
  const [progress, setProgress] = useState<Progress>(
    instant ? FINAL : { state: "listening", words: 0, rows: 0 },
  );
  const [run, setRun] = useState(0);

  function replay() {
    setProgress({ state: "listening", words: 0, rows: 0 });
    setRun((n) => n + 1);
  }

  useEffect(() => {
    if (instant) return;
    const timers: ReturnType<typeof setTimeout>[] = [];
    const at = (ms: number, change: Partial<Progress>) =>
      timers.push(setTimeout(() => setProgress((p) => ({ ...p, ...change })), ms));
    UTTERANCE.forEach((_, i) => at(START_MS + i * WORD_MS, { words: i + 1 }));
    const heardAt = START_MS + UTTERANCE.length * WORD_MS + 300;
    at(heardAt, { state: "checking" });
    ROWS.forEach((_, i) => at(heardAt + 400 + i * ROW_MS, { rows: i + 1 }));
    at(heardAt + 400 + (ROWS.length - 1) * ROW_MS, { state: "waiting" });
    return () => timers.forEach(clearTimeout);
  }, [instant, run]);

  const shownRows = ROWS.slice(0, progress.rows);
  return (
    <section
      className="lp-example lp-in"
      aria-label={copy.ui.exampleLabel}
      data-state={progress.state}
    >
      <div className="lp-example-head">
        <b>Ravi</b>
        <span className="lp-example-site">Sunrise Hospital · VRF-02</span>
        <span className="lp-example-tag">{copy.ui.exampleLabel}</span>
      </div>
      <div className="lp-example-state">
        <LiveState state={progress.state} copy={copy} announce={false} waitingSeconds={12} />
      </div>
      <p className="lp-heard">
        <span className="lp-label">{copy.ui.exampleHeard}</span>
        {UTTERANCE.slice(0, progress.words).join(" ")}
      </p>
      <ul className="lp-steps">
        {shownRows.map((row, index) => (
          <li
            key={row.text}
            className={`lp-step lp-step-${row.tone}${index < shownRows.length - 1 ? " lp-old" : ""}`}
          >
            <span className="lp-mark" aria-hidden="true">
              {row.mark}
            </span>
            <span>
              {row.text}
              {row.sub && <small>{row.sub}</small>}
            </span>
            <time>{row.time}</time>
          </li>
        ))}
      </ul>
      {!instant && (
        <button type="button" className="lp-replay" onClick={replay}>
          {copy.ui.replay}
        </button>
      )}
    </section>
  );
}
