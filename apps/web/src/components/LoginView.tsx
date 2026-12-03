import { useEffect, useRef, useState } from "react";
import { copyFor } from "../core/copy";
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

  useEffect(() => {
    const clientId = config.google_client_id;
    if (!clientId || !googleBtnRef.current) return;

    const renderGoogle = () => {
      const idApi = window.google?.accounts?.id;
      if (!idApi || !googleBtnRef.current) return;
      idApi.initialize({
        client_id: clientId,
        callback: async (resp) => {
          if (!resp.credential) return;
          setBusy(true);
          setError(null);
          try {
            const session = await loginWithGoogle(resp.credential);
            onSignedIn(session);
          } catch (err) {
            setError(err instanceof Error ? err.message : "Google sign-in failed");
          } finally {
            setBusy(false);
          }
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
      return;
    }

    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://accounts.google.com/gsi/client"]',
    );
    if (existing) {
      existing.addEventListener("load", renderGoogle);
      return () => existing.removeEventListener("load", renderGoogle);
    }

    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = renderGoogle;
    document.head.appendChild(script);
  }, [config.google_client_id, onSignedIn]);

  async function handleDemo(userId: string) {
    setBusy(true);
    setError(null);
    try {
      const session = await loginDemo(userId);
      onSignedIn(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Demo sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-panel">
      <section className="card">
        <div className="stack">
          <h1>{copy.signIn}</h1>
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
    </main>
  );
}
