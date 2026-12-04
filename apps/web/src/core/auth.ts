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
  const response = await fetchFn(`/v1${path}`, {
    method: "POST",
    credentials: "include",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    const err = (await response.json().catch(() => ({}))) as { detail?: string; message?: string };
    throw new Error(err.detail ?? err.message ?? response.statusText);
  }
  return (await response.json()) as T;
}

export async function fetchAuthConfig(fetchFn: typeof fetch = fetch): Promise<AuthConfig> {
  const response = await fetchFn("/v1/auth/config", { credentials: "include" });
  if (!response.ok) {
    return { google_client_id: null, demo_login_enabled: false };
  }
  return (await response.json()) as AuthConfig;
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

export function refreshSession(fetchFn: typeof fetch = fetch): Promise<AuthSession> {
  return authPost<AuthSession>("/auth/refresh", undefined, fetchFn);
}

export function logoutSession(fetchFn: typeof fetch = fetch): Promise<{ ok: boolean }> {
  return authPost<{ ok: boolean }>("/auth/logout", undefined, fetchFn);
}
