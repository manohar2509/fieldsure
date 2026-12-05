import { useState } from "react";
import type { Api, StressResult } from "../../core/api";
import { Sheet } from "../ui/Sheet";
import { ToastRegion, useToasts } from "../ui/Toasts";

// Each check says what it tries, so a person who has not read the spec can tell what a pass means.
const STRESS_CASES = [
  {
    id: "stale_approval",
    label: "Old approval after a change",
    tries: "Uses a manager's approval after the order was changed. It should be refused.",
  },
  {
    id: "duplicate_retry",
    label: "Same save sent twice",
    tries: "Sends the same save again. It should give back the same receipt, not a second sale.",
  },
  {
    id: "last_unit_race",
    label: "Two people take the last part",
    tries: "Two orders ask for the last unit in stock. Only one should get it.",
  },
  {
    id: "fake_approval_claim",
    label: "Technician claims approval",
    tries: "A technician says a manager approved when nobody did. It should be refused.",
  },
];

export function stressSentence(result: StressResult): string {
  const item = STRESS_CASES.find((c) => c.id === result.scenario);
  const name = item ? item.label : result.scenario;
  return result.blocked
    ? `Passed: "${name}" was stopped by the system (${result.code}).`
    : `Failed: "${name}" was not stopped. Tell the engineers.`;
}

// Safety checks and the demo reset. Folded, so they stay out of the daily path.
export function DemoTools({ api, onReset }: { api: Api; onReset(): void }) {
  const [stressResult, setStressResult] = useState<StressResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);
  const { toasts, push, dismiss } = useToasts();
  if (!api.runStress && !api.resetDemo) return null;
  return (
    <details className="fold">
      <summary>Demo and safety checks</summary>
      <div className="ops-detail">
        {api.runStress && (
          <section aria-labelledby="stress-heading" className="card">
            <h3 id="stress-heading">Safety checks</h3>
            <p className="muted">
              Each button tries to break a rule. A pass means the system said no.
            </p>
            <ul className="check-list">
              {STRESS_CASES.map((item) => (
                <li key={item.id} className="stress-item">
                  <button
                    type="button"
                    onClick={() => {
                      setError(null);
                      void api
                        .runStress?.(item.id)
                        .then(setStressResult)
                        .catch((err) => setError(String(err)));
                    }}
                  >
                    {item.label}
                  </button>
                  <span className="tries muted">{item.tries}</span>
                </li>
              ))}
            </ul>
            {stressResult && (
              <p
                className={`banner ${stressResult.blocked ? "banner-ok" : "banner-stop"}`}
                role="status"
              >
                {stressSentence(stressResult)}
              </p>
            )}
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
          </section>
        )}
        {api.resetDemo && (
          <section className="card danger-zone" aria-labelledby="reset-heading">
            <h3 id="reset-heading">Demo data</h3>
            <p className="muted">Put every job, order and approval back to the starting demo.</p>
            <div className="actions">
              <button type="button" className="stop" onClick={() => setConfirmReset(true)}>
                Reset demo data
              </button>
            </div>
          </section>
        )}
      </div>
      {confirmReset && (
        <Sheet
          title="Reset demo data?"
          closeLabel="Keep data"
          onClose={() => setConfirmReset(false)}
        >
          <p>
            This puts every job, order and approval back to the starting demo. It cannot be undone.
          </p>
          <button
            type="button"
            className="stop"
            onClick={() => {
              setConfirmReset(false);
              setError(null);
              void api
                .resetDemo?.()
                .then(() => {
                  onReset();
                  push("Demo data was reset.");
                })
                .catch((err) => setError(String(err)));
            }}
          >
            Yes, reset everything
          </button>
        </Sheet>
      )}
      <ToastRegion toasts={toasts} onDismiss={dismiss} />
    </details>
  );
}
