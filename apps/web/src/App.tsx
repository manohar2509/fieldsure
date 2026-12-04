import { useEffect, useState } from "react";
import { asLang, copyFor, LANG_ATTR } from "./core/copy";
import { usePrefs } from "./core/prefs";
import { useSessionRefresh } from "./core/useSessionRefresh";
import { NavLink, Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { LoginView } from "./components/LoginView";
import { BrandMark } from "./components/ui/BrandMark";
import { UserMenu } from "./components/ui/UserMenu";
import {
  fetchAuthConfig,
  logoutSession,
  refreshSession,
  roleHomePath,
  type AuthConfig,
  type AuthSession,
  type UserAccount,
} from "./core/auth";
import { Manager } from "./screens/Manager";
import { Ops } from "./screens/Ops";
import { Tech } from "./screens/Tech";
import { ServicesFromToken } from "./services";

const ROLE_NAV: Record<UserAccount["role"], { to: string; label: string }> = {
  technician: { to: "/tech", label: "Jobs" },
  manager: { to: "/manager", label: "Approvals" },
  ops: { to: "/ops", label: "Operations" },
};

const ROLE_BADGE: Record<UserAccount["role"], string> = {
  technician: "Technician",
  manager: "Manager",
  ops: "Ops",
};

export function App() {
  const [searchParams] = useSearchParams();
  const [config, setConfig] = useState<AuthConfig>({
    google_client_id: null,
    demo_login_enabled: false,
  });
  const [session, setSession] = useState<AuthSession | null>(null);
  const [booting, setBooting] = useState(true);
  const [bootError, setBootError] = useState(false);
  const [bootAttempt, setBootAttempt] = useState(0);
  const [signingOut, setSigningOut] = useState<"pending" | "failed" | null>(null);
  const [exitLanguage, setExitLanguage] = useState("en");
  const refreshRetrying = useSessionRefresh(session, setSession);

  useEffect(() => {
    let active = true;
    Promise.all([fetchAuthConfig(), refreshSession().catch(() => null)])
      .then(([cfg, restored]) => {
        if (!active) return;
        setConfig(cfg);
        setSession(restored);
        setBooting(false);
      })
      .catch(() => {
        if (!active) return;
        setBootError(true);
        setBooting(false);
      });
    return () => {
      active = false;
    };
  }, [bootAttempt]);

  const prefs = usePrefs();
  useEffect(() => {
    document.documentElement.classList.toggle("bright-sun", prefs.brightSun);
  }, [prefs.brightSun]);

  const signedInLanguage = session?.user.language;
  useEffect(() => {
    document.documentElement.lang = LANG_ATTR[asLang(signedInLanguage)];
  }, [signedInLanguage]);

  async function handleSignOut() {
    if (session) setExitLanguage(session.user.language);
    setSigningOut("pending");
    setSession(null);
    try {
      await logoutSession();
      setSigningOut(null);
    } catch {
      setSigningOut("failed");
    }
  }

  function handleUserUpdated(user: UserAccount) {
    setSession((prev) =>
      prev?.user.id === user.id && prev.user.org_id === user.org_id ? { ...prev, user } : prev,
    );
  }

  const user = session?.user ?? null;
  const navItem = user ? ROLE_NAV[user.role] : null;
  const home = user ? roleHomePath(user.role) : "/login";

  return (
    <ServicesFromToken
      token={session?.access_token ?? ""}
      identity={user ? `${user.org_id}:${user.id}:${user.role}` : "signed-out"}
    >
      {refreshRetrying && (
        <p className="banner" role="status">
          {copyFor(asLang(user?.language)).sessionRetrying}
        </p>
      )}
      {user && user.role !== "technician" && (
        <header className="shell-header">
          <span className="brand-mark">
            <BrandMark size={26} />
            FieldSure
          </span>
          {user && navItem && (
            <nav aria-label="Screens" className="shell-nav">
              <NavLink to={navItem.to}>{navItem.label}</NavLink>
            </nav>
          )}
          <span className="shell-spacer" />
          {user && (
            <UserMenu
              copy={copyFor(asLang(user.language))}
              name={user.name}
              roleLabel={ROLE_BADGE[user.role]}
              onSignOut={() => void handleSignOut()}
            />
          )}
        </header>
      )}

      {signingOut ? (
        <main>
          <p role={signingOut === "failed" ? "alert" : "status"}>
            {
              copyFor(asLang(exitLanguage))[
                signingOut === "failed" ? "signOutFailed" : "signingOut"
              ]
            }
          </p>
          {signingOut === "failed" && (
            <button type="button" onClick={() => void handleSignOut()}>
              {copyFor(asLang(exitLanguage)).tryAgain}
            </button>
          )}
        </main>
      ) : bootError ? (
        <main>
          <p role="alert">Could not connect to FieldSure. Check your connection and retry.</p>
          <button
            type="button"
            onClick={() => {
              setBootError(false);
              setBooting(true);
              setBootAttempt((value) => value + 1);
            }}
          >
            {copyFor("en").tryAgain}
          </button>
        </main>
      ) : booting ? (
        <main className="boot">
          <BrandMark size={44} />
          <p className="muted" role="status">
            {copyFor("en").restoring}
          </p>
        </main>
      ) : !user ? (
        <Routes>
          <Route
            path="/login"
            element={
              <LoginView
                config={config}
                invitedEmail={searchParams.get("email")}
                onSignedIn={setSession}
              />
            }
          />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      ) : (
        <Routes>
          <Route
            path="/tech"
            element={
              user.role === "technician" ? (
                <Tech
                  user={user}
                  onUserUpdated={handleUserUpdated}
                  onSignOut={() => void handleSignOut()}
                />
              ) : (
                <Navigate to={home} replace />
              )
            }
          />
          <Route
            path="/manager"
            element={
              user.role === "manager" ? <Manager user={user} /> : <Navigate to={home} replace />
            }
          />
          <Route
            path="/ops"
            element={user.role === "ops" ? <Ops /> : <Navigate to={home} replace />}
          />
          <Route path="*" element={<Navigate to={home} replace />} />
        </Routes>
      )}
    </ServicesFromToken>
  );
}
