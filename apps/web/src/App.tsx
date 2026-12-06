import { useEffect, useState } from "react";
import { asLang, copyFor, langAttr, type Copy } from "./core/copy";
import { CopyProvider, scriptFor } from "./copy";
import { usePrefs } from "./core/prefs";
import { useSessionRefresh } from "./core/useSessionRefresh";
import { Navigate, Route, Routes, useLocation, useSearchParams } from "react-router-dom";
import { LoginView } from "./components/LoginView";
import { AppShell } from "./components/ui/AppShell";
import { BrandMark } from "./components/ui/BrandMark";
import {
  fetchAuthConfig,
  logoutSession,
  refreshSession,
  roleHomePath,
  type AuthConfig,
  type AuthSession,
  type UserAccount,
} from "./core/auth";
import { Profile } from "./components/Profile";
import { Manager } from "./screens/Manager";
import { OPS_TABS } from "./components/ops/OpsTabBar";
import { Ops } from "./screens/Ops";
import { Tech } from "./screens/Tech";
import { CustomerReport } from "./screens/CustomerReport";
import { ReportPrint } from "./screens/ReportPrint";
import { ServicesFromToken } from "./services";

const ROLE_NAV: Record<UserAccount["role"], { to: string; label: string }> = {
  technician: { to: "/tech", label: "Jobs" },
  manager: { to: "/manager", label: "Approvals" },
  ops: { to: "/ops", label: "Operations" },
};

// The customer link is public and read only: it needs no session, so it skips the sign-in boot.
export function App() {
  const { pathname } = useLocation();
  if (pathname.startsWith("/r/")) {
    return (
      <Routes>
        <Route path="/r/:token" element={<CustomerReport />} />
      </Routes>
    );
  }
  return <SignedInApp />;
}

function SignedInApp() {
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
  const [exitCopy, setExitCopy] = useState<Copy>(() => copyFor("en"));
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
  const signedInRole = session?.user.role;
  useEffect(() => {
    document.documentElement.lang = langAttr(
      asLang(signedInLanguage),
      scriptFor(signedInRole, prefs.script),
    );
  }, [signedInLanguage, signedInRole, prefs.script]);

  async function handleSignOut() {
    if (session)
      setExitCopy(
        copyFor(asLang(session.user.language), scriptFor(session.user.role, prefs.script)),
      );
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
  const home = user ? roleHomePath(user.role) : "/login";

  function shellFor(person: UserAccount) {
    const copy = copyFor(asLang(person.language), scriptFor(person.role, prefs.script));
    return {
      copy,
      user: { name: person.name, roleLabel: copy.profilePage.roles[person.role] },
      nav:
        person.role === "manager"
          ? [
              { to: "/manager", label: copy.mgrx.tabApprovals, end: true, badge: true },
              { to: "/manager/team", label: copy.mgrx.tabTeam },
              { to: "/manager/history", label: copy.mgrx.tabHistory },
            ]
          : person.role === "ops"
            ? OPS_TABS.map((tab) => ({ to: tab.to, label: tab.label, end: tab.end }))
            : [ROLE_NAV[person.role]],
      onSignOut: () => void handleSignOut(),
    };
  }

  return (
    <ServicesFromToken
      token={session?.access_token ?? ""}
      identity={user ? `${user.org_id}:${user.id}:${user.role}` : "signed-out"}
    >
      {refreshRetrying && (
        <p className="banner" role="status">
          {copyFor(asLang(user?.language), scriptFor(user?.role, prefs.script)).sessionRetrying}
        </p>
      )}
      {signingOut ? (
        <main>
          <p role={signingOut === "failed" ? "alert" : "status"}>
            {exitCopy[signingOut === "failed" ? "signOutFailed" : "signingOut"]}
          </p>
          {signingOut === "failed" && (
            <button type="button" onClick={() => void handleSignOut()}>
              {exitCopy.tryAgain}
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
            path="/manager/*"
            element={
              user.role === "manager" ? (
                <AppShell {...shellFor(user)}>
                  <Manager user={user} />
                </AppShell>
              ) : (
                <Navigate to={home} replace />
              )
            }
          />
          <Route
            path="/ops/*"
            element={
              user.role === "ops" ? (
                <AppShell {...shellFor(user)}>
                  <Ops />
                </AppShell>
              ) : (
                <Navigate to={home} replace />
              )
            }
          />
          <Route
            path="/report/:workOrderId"
            element={
              <CopyProvider language={user.language} role={user.role}>
                <ReportPrint />
              </CopyProvider>
            }
          />
          <Route
            path="/profile"
            element={
              <AppShell {...shellFor(user)} frame={user.role === "technician" ? "phone" : "wide"}>
                <CopyProvider language={user.language} role={user.role}>
                  <Profile user={user} onUserUpdated={handleUserUpdated} />
                </CopyProvider>
              </AppShell>
            }
          />
          <Route path="*" element={<Navigate to={home} replace />} />
        </Routes>
      )}
    </ServicesFromToken>
  );
}
