import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import type { Copy } from "../core/copy";
import { LiveState, type LiveStateName } from "./ui/LiveState";

// Made-up data only. The card is labelled "Example, not live" and nothing in it is read from the
// server.
interface Row {
  tone: "ok" | "warn" | "stop";
  mark: string;
  text: string;
  sub?: string;
  time: string;
  /** The live state while this row is the newest one. Default: checking. */
  state?: LiveStateName;
}

interface Flow {
  id: string;
  tab: string;
  who: string;
  site: string;
  utterance: string;
  rows: Row[];
}

const FLOWS: [Flow, ...Flow[]] = [
  {
    id: "approval",
    tab: "Approval",
    who: "Ravi",
    site: "Sunrise Hospital · VRF-02",
    utterance: "do pressure sensor badlo, aur 2 kilo R410A gas",
    rows: [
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
      {
        tone: "ok",
        mark: "…",
        text: "Sent to Priya",
        sub: "Waiting",
        time: "0:06",
        state: "waiting",
      },
    ],
  },
  {
    id: "covered",
    tab: "Covered",
    who: "Suresh",
    site: "City Mall · AHU-04",
    utterance: "valve actuator maarchali, okka piece",
    rows: [
      { tone: "ok", mark: "✓", text: "Heard: valve actuator, 1 piece", time: "0:02" },
      { tone: "ok", mark: "✓", text: "Part found: Valve actuator VA-12", time: "0:02" },
      { tone: "ok", mark: "✓", text: "Covered by contract", time: "0:03" },
      { tone: "ok", mark: "✓", text: "Not replaced recently", time: "0:03" },
      { tone: "ok", mark: "✓", text: "On van V-09, 3 in stock", time: "0:04" },
      {
        tone: "ok",
        mark: "✓",
        text: "Within your limit",
        sub: "No approval needed",
        time: "0:04",
      },
      {
        tone: "ok",
        mark: "…",
        text: "Read back to you",
        sub: "Say “avunu confirm”",
        time: "0:05",
        state: "readback",
      },
      {
        tone: "ok",
        mark: "✓",
        text: "Confirmed and saved once",
        sub: "Sent to the ERP",
        time: "0:09",
        state: "listening",
      },
    ],
  },
  {
    id: "cancel",
    tab: "Cancel",
    who: "Ravi",
    site: "Orchid Towers · CH-01",
    utterance: "pichla order cancel karo",
    rows: [
      { tone: "ok", mark: "✓", text: "Heard: cancel the last order", time: "0:02" },
      { tone: "ok", mark: "✓", text: "Found: 2 kg R410A, 2:14 pm", time: "0:02" },
      { tone: "ok", mark: "✓", text: "2 kg R410A goes back on van V-17", time: "0:03" },
      {
        tone: "ok",
        mark: "…",
        text: "Read back to you",
        sub: "Say “haan confirm”",
        time: "0:04",
        state: "readback",
      },
      {
        tone: "ok",
        mark: "✓",
        text: "Cancelled and stock put back",
        sub: "ERP updated in order",
        time: "0:07",
        state: "listening",
      },
    ],
  },
];

const START_MS = 500;
const WORD_MS = 130;
const ROW_MS = 800;
const HOLD_MS = 4500;

interface Progress {
  words: number;
  rows: number;
}

// Progress belongs to one run of one flow. A stale key reads as "not started", so no effect has
// to reset it.
interface Tracked extends Progress {
  key: string;
}

const NOT_STARTED: Progress = { words: 0, rows: 0 };

function wordsOf(flow: Flow): string[] {
  return flow.utterance.split(" ");
}

// The state follows the counters: listening before the first word, hearing while the words
// arrive, checking until the first step, then the newest step that names a state.
function stateAt(flow: Flow, { words, rows }: Progress): LiveStateName {
  if (words === 0) return "listening";
  if (words < wordsOf(flow).length) return "hearing";
  for (let i = rows - 1; i >= 0; i--) {
    const state = flow.rows[i]?.state;
    if (state) return state;
  }
  return "checking";
}

function finalOf(flow: Flow): Progress {
  return { words: wordsOf(flow).length, rows: flow.rows.length };
}

// The product loop in one small card, as three short flows that follow each other: a request
// that needs a manager, one that does not, and a cancel by voice. It starts when the card is on
// screen, every time the page loads. Pause shows the end of the current flow and sets no
// timers. Timers are cleared when the card goes away, a flow is picked, or pause is pressed.
// `loop` is false for people who asked for less motion: one flow plays through and the next is
// picked by hand.
export function FirstPageExample({ copy, loop = true }: { copy: Copy; loop?: boolean }) {
  const [index, setIndex] = useState(0);
  const [run, setRun] = useState(0);
  const [paused, setPaused] = useState(false);
  const [visible, setVisible] = useState(() => typeof IntersectionObserver === "undefined");
  const [tracked, setTracked] = useState<Tracked>({ key: "", ...NOT_STARTED });
  const root = useRef<HTMLElement | null>(null);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const flow = FLOWS[index] ?? FLOWS[0];

  useEffect(() => {
    const el = root.current;
    if (visible || !el || typeof IntersectionObserver === "undefined") return;
    const watcher = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) setVisible(true);
      },
      { threshold: 0.25 },
    );
    watcher.observe(el);
    return () => watcher.disconnect();
  }, [visible]);

  const key = `${index}:${run}`;
  useEffect(() => {
    if (paused || !visible) return;
    const timers: ReturnType<typeof setTimeout>[] = [];
    const at = (ms: number, change: Partial<Progress>) =>
      timers.push(
        setTimeout(
          () =>
            setTracked((t) => ({ ...(t.key === key ? t : { key, ...NOT_STARTED }), ...change })),
          ms,
        ),
      );
    const words = wordsOf(flow);
    words.forEach((_, i) => at(START_MS + i * WORD_MS, { words: i + 1 }));
    const heardAt = START_MS + words.length * WORD_MS + 300;
    flow.rows.forEach((_, i) => at(heardAt + 500 + i * ROW_MS, { rows: i + 1 }));
    if (loop) {
      const doneAt = heardAt + 500 + (flow.rows.length - 1) * ROW_MS + HOLD_MS;
      timers.push(setTimeout(() => setIndex((n) => (n + 1) % FLOWS.length), doneAt));
    }
    return () => timers.forEach(clearTimeout);
  }, [flow, key, paused, visible, loop]);

  function togglePause() {
    setPaused((p) => !p);
    setRun((n) => n + 1);
  }

  function pick(next: number) {
    setIndex(next);
    setRun((n) => n + 1);
  }

  function onTabKey(event: KeyboardEvent<HTMLButtonElement>, from: number) {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = (from + step + FLOWS.length) % FLOWS.length;
    pick(next);
    tabs.current[next]?.focus();
  }

  const progress: Progress = paused ? finalOf(flow) : tracked.key === key ? tracked : NOT_STARTED;
  const shownRows = flow.rows.slice(0, progress.rows);
  const heard = wordsOf(flow).slice(0, progress.words).join(" ");
  const state = stateAt(flow, progress);
  return (
    <section
      ref={root}
      className="lp-example lp-in"
      aria-label={copy.ui.exampleLabel}
      data-state={state}
      data-flow={flow.id}
    >
      <div className="lp-example-head">
        <b>{flow.who}</b>
        <span className="lp-example-site">{flow.site}</span>
        <span className="lp-example-tag">{copy.ui.exampleLabel}</span>
      </div>
      <div className="lp-example-bar">
        <div className="lp-tabs" role="tablist" aria-label={copy.ui.exampleFlows}>
          {FLOWS.map((item, i) => (
            <button
              key={item.id}
              ref={(el) => {
                tabs.current[i] = el;
              }}
              type="button"
              role="tab"
              aria-selected={i === index}
              tabIndex={i === index ? 0 : -1}
              className="lp-tab"
              onClick={() => pick(i)}
              onKeyDown={(event) => onTabKey(event, i)}
            >
              {item.tab}
            </button>
          ))}
        </div>
        <button type="button" className="lp-pause" aria-pressed={paused} onClick={togglePause}>
          {paused ? copy.ui.play : copy.ui.pause}
        </button>
      </div>
      <div className="lp-example-state">
        <LiveState state={state} copy={copy} announce={false} waitingSeconds={12} />
      </div>
      <p className="lp-heard">
        <span className="lp-label">{copy.ui.exampleHeard}</span>
        {heard}
      </p>
      <ul className="lp-steps">
        {shownRows.map((row, i) => (
          <li
            key={`${flow.id}-${row.text}`}
            className={`lp-step lp-step-${row.tone}${i < shownRows.length - 1 ? " lp-old" : ""}`}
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
    </section>
  );
}
