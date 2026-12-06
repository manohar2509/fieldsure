import { errorDetail } from "./api";

export type UserRole = "technician" | "manager" | "ops";
export type UserStatus = "invited" | "active" | "disabled";

export interface UserAccount {
  id: string;
  org_id: string;
  email: string | null;
  name: string;
  phone: string | null;
  role: UserRole;
  status: UserStatus;
  language: string;
  manager_id?: string | null;
  van_warehouse_id: string | null;
  depot_warehouse_id: string | null;
  default_tech_cap_paise: number | null;
  employee_code: string | null;
  territory: string | null;
  approval_limit_paise: number | null;
  region: string | null;
  notify_email: boolean | null;
  created_at?: string | null;
  last_login_at?: string | null;
  // Names the server adds on GET /v1/auth/me (change request 26).
  manager_name?: string | null;
  van_warehouse_name?: string | null;
  depot_warehouse_name?: string | null;
  team?: { id: string; name: string }[];
  invite_email_sent?: boolean;
  invite_email_status?: "disabled" | "accepted" | "failed" | "unknown";
}

export interface AuthConfig {
  google_client_id: string | null;
  demo_login_enabled: boolean;
}

export interface AuthSession {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserAccount;
}

export interface WarehouseSummary {
  id: string;
  name: string;
  kind: "van" | "depot" | "procurement";
}

export interface AdminUsersResponse {
  users: UserAccount[];
  warehouses: WarehouseSummary[];
}

export interface InviteUserPayload {
  email: string;
  name: string;
  role: UserRole;
  language: string;
  phone?: string | null;
  manager_id?: string | null;
  van_warehouse_id?: string | null;
  depot_warehouse_id?: string | null;
  default_tech_cap_paise?: number;
  employee_code?: string | null;
  territory?: string | null;
  approval_limit_paise?: number | null;
  region?: string | null;
}

export interface UpdateUserPayload {
  email?: string;
  name?: string;
  phone?: string | null;
  status?: UserStatus;
  language?: string;
  manager_id?: string | null;
  van_warehouse_id?: string | null;
  depot_warehouse_id?: string | null;
  approval_limit_paise?: number | null;
}

export function roleHomePath(role: UserRole): "/tech" | "/manager" | "/ops" {
  if (role === "manager") return "/manager";
  if (role === "ops") return "/ops";
  return "/tech";
}

async function authPost<T>(
  path: string,
  body?: unknown,
  fetchFn: typeof fetch = fetch,
): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);
  try {
    const response = await fetchFn(`/v1${path}`, {
      method: "POST",
      credentials: "include",
      signal: controller.signal,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    if (!response.ok) {
      const err = (await response.json().catch(() => ({}))) as {
        detail?: unknown;
        message?: string;
      };
      throw new AuthRequestError(
        errorDetail(err.detail).message ?? err.message ?? response.statusText,
        response.status,
      );
    }
    return (await response.json()) as T;
  } finally {
    clearTimeout(timeout);
  }
}

export class AuthRequestError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
  }
}

export async function fetchAuthConfig(fetchFn: typeof fetch = fetch): Promise<AuthConfig> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10_000);
  try {
    const response = await fetchFn("/v1/auth/config", {
      credentials: "include",
      signal: controller.signal,
    });
    if (!response.ok)
      throw new AuthRequestError("Could not load sign-in settings", response.status);
    return (await response.json()) as AuthConfig;
  } finally {
    clearTimeout(timeout);
  }
}

export function loginWithGoogle(
  idToken: string,
  fetchFn: typeof fetch = fetch,
): Promise<AuthSession> {
  return authPost<AuthSession>("/auth/google", { id_token: idToken }, fetchFn);
}

export function loginDemo(userId: string, fetchFn: typeof fetch = fetch): Promise<AuthSession> {
  return authPost<AuthSession>("/auth/demo", { user_id: userId }, fetchFn);
}

let refreshInFlight: Promise<AuthSession> | null = null;

export function refreshSession(fetchFn: typeof fetch = fetch): Promise<AuthSession> {
  if (!refreshInFlight) {
    const pending = authPost<AuthSession>("/auth/refresh", undefined, fetchFn);
    refreshInFlight = pending;
    const clear = () => {
      if (refreshInFlight === pending) refreshInFlight = null;
    };
    void pending.then(clear, clear);
  }
  return refreshInFlight;
}

export async function logoutSession(fetchFn: typeof fetch = fetch): Promise<{ ok: boolean }> {
  // A rotated cookie must arrive (or its fetch be aborted) before logout revokes it.
  // Ignoring a late refresh's React state alone cannot prevent a late Set-Cookie.
  await refreshInFlight?.catch(() => undefined);
  return authPost<{ ok: boolean }>("/auth/logout", undefined, fetchFn);
}
