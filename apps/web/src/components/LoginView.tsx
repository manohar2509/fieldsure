import { Fragment, useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import { copyFor } from "../core/copy";
import { BrandMark } from "./ui/BrandMark";
import { FirstPageExample } from "./FirstPageExample";
import { loginDemo, loginWithGoogle, type AuthConfig, type AuthSession } from "../core/auth";

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize(opts: {
            client_id: string;
            callback: (resp: { credential?: string }) => void;
          }): void;
          renderButton(el: HTMLElement, opts: Record<string, unknown>): void;
        };
      };
    };
  }
}

// Names only. The ids are what the server needs, not what a person should read.
const DEMO_USERS = [
  { id: "T-17", label: "Ravi" },
  { id: "T-22", label: "Suresh" },
  { id: "M-03", label: "Priya" },
  { id: "O-01", label: "Ops Desk" },
];

const copy = copyFor("en");

const HEADLINE = ["Say the repair.", "We check it.", "You confirm it."];

// One span per word so each can rise in turn. The middle sentence is dimmer.
const WORDS = HEADLINE.flatMap((sentence, group) =>
  sentence.split(" ").map((text) => ({ text, dim: group === 1 })),
);

const SEEN_KEY = "fieldsure.first-page-seen";

// The staged entrance plays once per browser session. Storage can be blocked, so every access is
// guarded; without it the page simply plays every time.
function seenThisSession(): boolean {
  try {
    return sessionStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return false;
  }
}

function markSeen(): void {
  try {
    sessionStorage.setItem(SEEN_KEY, "1");
  } catch {
    // Not available: the entrance plays again next time.
  }
}

function prefersReducedMotion(): boolean {
  return (
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function LoginView({
  config,
  invitedEmail,
  onSignedIn,
}: {
  config: AuthConfig;
  invitedEmail: string | null;
  onSignedIn(session: AuthSession): void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const googleBtnRef = useRef<HTMLDivElement | null>(null);
  const mounted = useRef(false);
  const inFlight = useRef(false);
  const attempt = useRef(0);
  const signedIn = useRef(onSignedIn);
  useEffect(() => {
    signedIn.current = onSignedIn;
  }, [onSignedIn]);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      attempt.current += 1;
      inFlight.current = false;
    };
  }, []);

  const runLogin = useCallback(
    async (request: () => Promise<AuthSession>, current: () => boolean = () => true) => {
      if (!mounted.current || inFlight.current || !current()) return;
      inFlight.current = true;
      const thisAttempt = ++attempt.current;
      setBusy(true);
      setError(null);
      let accepted = false;
      const live = () => mounted.current && attempt.current === thisAttempt && current();
      try {
        const session = await request();
        if (live()) {
          accepted = true;
          signedIn.current(session);
        }
      } catch (err) {
        if (live()) setError(err instanceof Error ? err.message : "Sign-in failed");
      } finally {
        if (!accepted && attempt.current === thisAttempt) {
          inFlight.current = false;
          if (mounted.current) setBusy(false);
        }
      }
    },
    [],
  );

  useEffect(() => {
    const clientId = config.google_client_id;
    if (!clientId || !googleBtnRef.current) return;

    let active = true;
    const renderGoogle = () => {
      const idApi = window.google?.accounts?.id;
      if (!active || !mounted.current || !idApi || !googleBtnRef.current) return;
      idApi.initialize({
        client_id: clientId,
        callback: (resp) => {
          if (!active || !resp.credential) return;
          const credential = resp.credential;
          void runLogin(
            () => loginWithGoogle(credential),
            () => active,
          );
        },
      });
      googleBtnRef.current.innerHTML = "";
      idApi.renderButton(googleBtnRef.current, {
        theme: "outline",
        size: "large",
        text: "signin_with",
      });
    };

    if (window.google?.accounts?.id) {
      renderGoogle();
      return () => {
        active = false;
      };
    }

    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://accounts.google.com/gsi/client"]',
    );
    if (existing) {
      existing.addEventListener("load", renderGoogle);
      return () => {
        active = false;
        existing.removeEventListener("load", renderGoogle);
      };
    }

    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.addEventListener("load", renderGoogle);
    document.head.appendChild(script);
    return () => {
      active = false;
      script.removeEventListener("load", renderGoogle);
    };
  }, [config.google_client_id, runLogin]);

  function handleDemo(userId: string) {
    return runLogin(() => loginDemo(userId));
  }

  const [instant] = useState(seenThisSession);
  useEffect(() => markSeen(), []);

  return (
    <main className={`login-page ink-night${instant ? " login-instant" : ""}`}>
      <span className="lp-orb lp-orb-one lp-in" aria-hidden="true" />
      <span className="lp-orb lp-orb-two lp-in" aria-hidden="true" />
      <div className="lp-top">
        <span className="login-wordmark">
          <BrandMark size={30} />
          FieldSure
        </span>
      </div>
      <div className="lp-grid">
        <div className="lp-copy">
          <p className="lp-eyebrow lp-in">{copy.ui.firstEyebrow}</p>
          <h1 className="lp-headline" aria-label={HEADLINE.join(" ")}>
            {WORDS.map((word, index) => (
              <Fragment key={index}>
                {index > 0 && " "}
                <span
                  aria-hidden="true"
                  className={`lp-word lp-in${word.dim ? " lp-dim" : ""}`}
                  style={{ "--i": index } as CSSProperties}
                >
                  {word.text}
                </span>
              </Fragment>
            ))}
          </h1>
          <p className="lp-sub lp-in">{copy.ui.firstSub}</p>
          <section className="lp-signin lp-in" aria-labelledby="signin-title">
            <div className="stack">
              <h2 id="signin-title">{copy.signIn}</h2>
              <p className="muted">{copy.signInHelp}</p>
            </div>
            {invitedEmail && (
              <p className="invited">
                <strong>{copy.signInAs(invitedEmail)}</strong>
              </p>
            )}
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            {config.google_client_id ? (
              <div ref={googleBtnRef} className="google-signin-slot" />
            ) : (
              !config.demo_login_enabled && <p className="muted">{copy.signInNotConfigured}</p>
            )}
            {config.demo_login_enabled && (
              <details className="demo-login-list" open={!config.google_client_id}>
                <summary>{copy.demoFold}</summary>
                <p className="muted">{copy.demoHelp}</p>
                <div className="demo-people">
                  {DEMO_USERS.map((u) => (
                    <button
                      key={u.id}
                      type="button"
                      disabled={busy}
                      onClick={() => void handleDemo(u.id)}
                    >
                      {u.label}
                    </button>
                  ))}
                </div>
              </details>
            )}
          </section>
        </div>
        <FirstPageExample copy={copy} instant={instant || prefersReducedMotion()} />
      </div>
    </main>
  );
}
