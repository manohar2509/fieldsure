import { useEffect, useState } from "react";
import { asLang, copyFor, LANG_ATTR } from "./core/copy";
import { usePrefs } from "./core/prefs";
import { NavLink, Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { LoginView } from "./components/LoginView";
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

  useEffect(() => {
    let active = true;
    Promise.all([fetchAuthConfig(), refreshSession().catch(() => null)]).then(([cfg, restored]) => {
      if (!active) return;
      setConfig(cfg);
      setSession(restored);
      setBooting(false);
    });
    return () => {
      active = false;
    };
  }, []);

  const prefs = usePrefs();
  useEffect(() => {
    document.documentElement.classList.toggle("bright-sun", prefs.brightSun);
  }, [prefs.brightSun]);

  const signedInLanguage = session?.user.language;
  useEffect(() => {
    document.documentElement.lang = LANG_ATTR[asLang(signedInLanguage)];
  }, [signedInLanguage]);

  async function handleSignOut() {
    setSession(null);
    await logoutSession().catch(() => undefined);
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
    <ServicesFromToken token={session?.access_token ?? ""}>
      {user?.role !== "technician" && (
        <header className="shell-header">
          <span className="brand-mark">FieldSure</span>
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

      {booting ? (
        <main>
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
