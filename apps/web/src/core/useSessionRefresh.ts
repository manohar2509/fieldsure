import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { AuthRequestError, refreshSession, type AuthSession } from "./auth";

// Refresh before access expiry without unmounting a job or interrupting its voice session.
// A lost network retries; a revoked refresh session returns the person to sign-in.
export function useSessionRefresh(
  session: AuthSession | null,
  setSession: Dispatch<SetStateAction<AuthSession | null>>,
): boolean {
  const latest = useRef(session);
  useEffect(() => {
    latest.current = session;
  }, [session]);
  const [retryToken, setRetryToken] = useState<string | null>(null);
  const token = session?.access_token;
  const ttl = session?.expires_in;

  useEffect(() => {
    if (!token || !ttl) return;
    let active = true;
    let running = false;
    let timer: ReturnType<typeof setTimeout>;
    const refreshAt = Date.now() + Math.max(1000, (ttl - 60) * 1000);

    async function refresh() {
      if (!active || running) return;
      running = true;
      const started = latest.current?.user;
      try {
        const renewed = await refreshSession();
        if (!active) return;
        setSession((current) => {
          if (!current || current.access_token !== token) return current;
          if (
            current.user.id !== renewed.user.id ||
            current.user.org_id !== renewed.user.org_id ||
            current.user.role !== renewed.user.role
          )
            return null;
          return {
            ...renewed,
            user: {
              ...renewed.user,
              // A preference response that arrived during refresh is newer than its snapshot.
              ...(current.user !== started
                ? { language: current.user.language, phone: current.user.phone }
                : {}),
            },
          };
        });
        setRetryToken(null);
      } catch (error) {
        if (!active) return;
        if (error instanceof AuthRequestError && [401, 403].includes(error.status)) {
          setSession((current) => (current?.access_token === token ? null : current));
        } else {
          setRetryToken(token ?? null);
          timer = setTimeout(() => void refresh(), 10_000);
        }
      } finally {
        running = false;
      }
    }

    const resume = () => {
      if (document.visibilityState !== "hidden" && Date.now() >= refreshAt) {
        clearTimeout(timer);
        void refresh();
      }
    };
    timer = setTimeout(() => void refresh(), refreshAt - Date.now());
    document.addEventListener("visibilitychange", resume);
    window.addEventListener("online", resume);
    return () => {
      active = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", resume);
      window.removeEventListener("online", resume);
    };
  }, [token, ttl, setSession]);

  return retryToken !== null && retryToken === token;
}
