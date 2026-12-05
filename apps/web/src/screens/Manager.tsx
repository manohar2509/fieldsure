import { useEffect, useReducer, useRef, useState } from "react";
import { Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { HistoryView } from "../components/manager/HistoryView";
import { ManagerTabBar } from "../components/manager/ManagerTabBar";
import { QueueList } from "../components/manager/QueueList";
import { identity } from "../components/manager/managerModel";
import { RequestDetail } from "../components/manager/RequestDetail";
import { TeamView } from "../components/manager/TeamView";
import { useChangeGuard } from "../components/manager/useChangeGuard";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { ToastRegion, useToasts } from "../components/ui/Toasts";
import { useNarrow } from "../components/ui/useNarrow";
import { CopyProvider, useCopy } from "../copy";
import type { ApprovalItem } from "../core/api";
import type { UserAccount } from "../core/auth";
import { pendingCount } from "../core/pendingCount";
import { useDashboard } from "../core/useDashboard";
import { useLiveTick } from "../core/useLiveTick";
import { useCuePlayer, useDocumentTitle, useResource, useWakeLock } from "../hooks";
import { useServices } from "../services";

export function Manager({ user }: { user?: UserAccount } = {}) {
  return (
    <CopyProvider language={user?.language ?? "en"} role="manager">
      <ManagerScreen />
    </CopyProvider>
  );
}

function ManagerScreen() {
  const services = useServices();
  const copy = useCopy();
  const narrow = useNarrow();
  const [params, setParams] = useSearchParams();
  const [refresh, reload] = useReducer((n: number) => n + 1, 0);
  const live = useLiveTick();
  const tick = live.tick + refresh;
  const { toasts, push, dismiss } = useToasts();
  const approvals = useResource(
    services ? "approvals" : null,
    () => services!.api.listApprovals(),
    tick,
  );
  const dashboard = useDashboard(tick);
  const mgr = dashboard.data?.manager ?? null;
  const [picked, setPicked] = useState<ApprovalItem | null>(null);
  // Requests this manager has just decided: they leave the list at once, before the reload.
  const [decided, setDecided] = useState<ReadonlySet<string>>(new Set());
  const items = [...(approvals.data?.items ?? [])]
    .filter((item) => !decided.has(identity(item)))
    .sort((a, b) => Date.parse(a.requested_at) - Date.parse(b.requested_at));
  const filter = params.get("tech") ?? "";
  const visible = filter ? items.filter((item) => item.technician_id === filter) : items;
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  const team = mgr?.team ?? [];
  const names = new Map(team.map((member) => [member.id, member.name]));
  const nameOf = (id: string) => names.get(id) ?? id;

  // The badge on the tab is the same number as the list.
  const waiting = items.length;
  useEffect(() => {
    pendingCount.set(waiting);
    return () => pendingCount.set(0);
  }, [waiting]);

  // A new request makes a sound and a vibration once, a toast once, shows in the page title, and
  // keeps the screen awake while this page is open.
  useWakeLock(true);
  useDocumentTitle(items.length > 0 ? copy.mgrArrivalTitle(items.length) : copy.appName);
  const cues = useCuePlayer();
  const seen = useRef<Set<string> | null>(null);
  const loaded = approvals.data;
  useEffect(() => {
    if (!loaded) return;
    const ids = loaded.items.map(identity);
    if (seen.current === null) {
      seen.current = new Set(ids);
      return;
    }
    const known = seen.current;
    const fresh = loaded.items.filter((request) => !known.has(identity(request)));
    ids.forEach((id) => known.add(id));
    if (fresh.length > 0) {
      cues.play("arrival");
      push(copy.dash.toastArrived(fresh[0]!.work_order_id));
    }
    // The toast words come from the language, which does not change on this screen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, cues, push]);

  // On a wide screen the oldest request opens by itself. It is pinned as soon as it is shown, so a
  // later change to the list never swaps it for another request under the manager's hands.
  if (!narrow && !picked && visible[0]) setPicked(visible[0]);

  const current = picked && items.find((candidate) => identity(candidate) === identity(picked));
  const replacement = picked
    ? items.find(
        (other) => other.draft_id === picked.draft_id && identity(other) !== identity(picked),
      )
    : undefined;
  const guarded = useChangeGuard(picked ? identity(picked) : null);

  // J and K move between requests on a wide screen, unless the manager is typing or a dialog is up.
  useEffect(() => {
    if (narrow) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key !== "j" && event.key !== "k") return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      if (document.querySelector("[role='dialog']")) return;
      const index = visible.findIndex((item) => picked && identity(item) === identity(picked));
      const next = visible[index + (event.key === "j" ? 1 : -1)];
      if (next) setPicked(next);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [narrow, visible, picked]);

  const connected = !approvals.error && live.status === "open";
  const dashLoading = !dashboard.data && !dashboard.error;
  const dashFailed = !mgr && !dashLoading;

  const queue = (
    <>
      {!approvals.data && !approvals.error && (
        <Skeleton lines={3} onRetry={reload} failedText={copy.ui.skeletonFailed} />
      )}
      {approvals.error && (
        <div className="card dash-error" role="alert">
          <p>{approvals.error}</p>
          <button type="button" onClick={reload}>
            {copy.dash.tryAgain}
          </button>
        </div>
      )}
      {approvals.data && !approvals.error && items.length === 0 && (
        <EmptyState icon="check" title={copy.mgrNone}>
          {copy.dash.mgrNoneHelp}
        </EmptyState>
      )}
      {items.length > 0 && (
        <QueueList
          items={visible}
          copy={copy}
          now={now}
          nameOf={nameOf}
          selectedKey={picked ? identity(picked) : null}
          team={team}
          filter={filter}
          onFilter={(id) => setParams(id ? { tech: id } : {}, { replace: true })}
          onPick={setPicked}
        />
      )}
    </>
  );

  const detail = picked ? (
    <RequestDetail
      key={identity(picked)}
      item={picked}
      copy={copy}
      now={now}
      tech={nameOf(picked.technician_id)}
      facts={{
        othersWaiting: items.filter(
          (item) =>
            item.technician_id === picked.technician_id && identity(item) !== identity(picked),
        ).length,
        authorisedPaise: mgr?.authorised_7d_paise ?? null,
        limitPaise: mgr?.limit_paise ?? null,
        repeats: mgr?.repeats ?? [],
      }}
      pending={!!current}
      replacement={replacement}
      live={connected}
      guarded={guarded}
      tick={tick}
      narrow={narrow}
      onBack={() => setPicked(null)}
      onOpenNew={setPicked}
      onDecided={(text) => {
        const left = items.filter((item) => identity(item) !== identity(picked)).length;
        push(left > 0 ? `${text} ${copy.mgrx.nextWaiting(left)}` : text);
        setDecided((before) => new Set(before).add(identity(picked)));
        setPicked(null);
        reload();
      }}
      onStale={reload}
    />
  ) : null;

  const approvalsPage = (
    <main className={`manager mgr-approvals${picked ? " has-detail" : ""}`}>
      <h1 className="visually-hidden">{copy.dash.pageTitle}</h1>
      {!connected && (
        <p className="banner banner-stop" role="status">
          {copy.mgrNoConnection}
        </p>
      )}
      <div className="mgr-split">
        {(!narrow || !picked) && <div className="mgr-left">{queue}</div>}
        {(!narrow || picked) && (
          <div className="mgr-right">
            {detail ??
              (items.length > 0 ? (
                <p className="muted mgr-pick">{copy.mgrx.pickOne}</p>
              ) : (
                approvals.data && (
                  <EmptyState icon="check" title={copy.mgrNone}>
                    {copy.dash.mgrNoneHelp}
                  </EmptyState>
                )
              ))}
          </div>
        )}
      </div>
    </main>
  );

  return (
    <>
      <Routes>
        <Route index element={approvalsPage} />
        <Route
          path="team"
          element={
            dashLoading ? (
              <main className="manager mgr-page">
                <Skeleton lines={3} onRetry={reload} failedText={copy.ui.skeletonFailed} />
              </main>
            ) : (
              <TeamView team={team} items={items} now={now} copy={copy} />
            )
          }
        />
        <Route
          path="history"
          element={
            <HistoryView
              mgr={mgr}
              loading={dashLoading}
              failed={dashFailed}
              cancellations={approvals.data?.cancellations ?? []}
              copy={copy}
              onRetry={reload}
            />
          }
        />
        <Route path="*" element={<Navigate to="/manager" replace />} />
      </Routes>
      {!(narrow && picked) && <ManagerTabBar copy={copy} />}
      <ToastRegion toasts={toasts} onDismiss={dismiss} />
    </>
  );
}
