import { Fragment, useCallback, useEffect, useRef, useState, type CSSProperties } from "react";
import {
  copyFor,
  LANGUAGES,
  LANGUAGE_LABELS,
  LANGUAGE_TAGS,
  langAttr,
  type Lang,
} from "../core/copy";
import { DEFAULT_SCRIPT } from "../core/copy";
import { setPrefs, usePrefs } from "../core/prefs";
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
const DEMO_USERS: { id: string; label: string; role: "technician" | "manager" | "ops" }[] = [
  { id: "T-17", label: "Ravi", role: "technician" },
  { id: "T-22", label: "Suresh", role: "technician" },
  { id: "M-03", label: "Priya", role: "manager" },
  { id: "O-01", label: "Ops Desk", role: "ops" },
];

// The hero and the example card are English. The sign-in section follows the language chosen on
// this phone, so a person who does not read English can still sign in.
const english = copyFor("en");

const HEADLINE = ["Say the repair.", "We check it.", "You confirm it."];

// One block per sentence so a sentence never breaks across lines, one span per word so each can
// rise in turn. The middle sentence is dimmer.
const SENTENCES = HEADLINE.map((sentence) => sentence.split(" "));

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
  const [picked, setPicked] = useState<string | null>(null);
  const prefs = usePrefs();
  const copy = copyFor(prefs.loginLang, DEFAULT_SCRIPT);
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

  const [reducedMotion] = useState(prefersReducedMotion);

  return (
    <main className="login-page ink-night">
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
          <p className="lp-eyebrow lp-in">{english.ui.firstEyebrow}</p>
          <h1 className="lp-headline" aria-label={HEADLINE.join(" ")}>
            {SENTENCES.map((words, group) => (
              <span
                key={group}
                aria-hidden="true"
                className={`lp-sentence${group === 1 ? " lp-dim" : ""}`}
              >
                {words.map((text, i) => (
                  <Fragment key={i}>
                    {i > 0 && " "}
                    <span
                      className="lp-word lp-in"
                      style={{ "--i": group * 3 + i } as CSSProperties}
                    >
                      {text}
                    </span>
                  </Fragment>
                ))}
              </span>
            ))}
          </h1>
          <p className="lp-sub lp-in">{english.ui.firstSub}</p>
        </div>
        <FirstPageExample copy={english} loop={!reducedMotion} />
        <section
          className="lp-signin lp-in"
          aria-labelledby="signin-title"
          lang={langAttr(prefs.loginLang, DEFAULT_SCRIPT)}
        >
          <div className="login-langs" role="group" aria-label="Language · भाषा · భాష">
            {LANGUAGES.map((id) => (
              <button
                key={id}
                type="button"
                aria-pressed={prefs.loginLang === id}
                lang={LANGUAGE_TAGS[id]}
                onClick={() => setPrefs({ loginLang: id as Lang })}
              >
                {LANGUAGE_LABELS[id]}
              </button>
            ))}
          </div>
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
          ) : config.demo_login_enabled ? (
            <div className="stack">
              <button type="button" disabled className="google-off">
                {copy.googleButton}
              </button>
              <p className="muted">{copy.googleUnavailable}</p>
            </div>
          ) : (
            <p className="muted">{copy.signInNotConfigured}</p>
          )}
          {config.demo_login_enabled && (
            <details className="demo-login-list" open={!config.google_client_id}>
              <summary>{copy.demoFold}</summary>
              <p className="muted">{copy.demoHelp}</p>
              <div className="demo-people" role="radiogroup" aria-label={copy.demoPick}>
                {DEMO_USERS.map((u) => (
                  <label key={u.id} className={`demo-card${picked === u.id ? " on" : ""}`}>
                    <input
                      type="radio"
                      name="demo-person"
                      value={u.id}
                      checked={picked === u.id}
                      disabled={busy}
                      onChange={() => setPicked(u.id)}
                    />
                    <span className="demo-name">{u.label}</span>
                    <span className="demo-role">{copy.demoRoles[u.role]}</span>
                  </label>
                ))}
              </div>
              <button
                type="button"
                className="brand primary demo-continue"
                disabled={busy || !picked}
                onClick={() => picked && void handleDemo(picked)}
              >
                {picked
                  ? copy.demoContinue(DEMO_USERS.find((u) => u.id === picked)!.label)
                  : copy.demoPickFirst}
              </button>
            </details>
          )}
        </section>
      </div>
    </main>
  );
}
