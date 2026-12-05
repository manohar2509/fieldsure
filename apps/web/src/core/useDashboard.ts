import { useResource } from "../hooks";
import { useServices } from "../services";
import type { Dashboard } from "./api";

// The role's figures. `data` keeps the last answer while a new one loads, so a refresh never
// blanks the screen; `error` is set when the last load failed (a technician gets 403).
export function useDashboard(tick: number): {
  data: Dashboard | null;
  error: string | null;
} {
  const services = useServices();
  const api = services?.api;
  const loaded = useResource<Dashboard>(
    api?.getDashboard ? "dashboard" : null,
    () => api!.getDashboard!(),
    tick,
  );
  return { data: loaded.data, error: loaded.error };
}
