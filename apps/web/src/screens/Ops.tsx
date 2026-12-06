import { useEffect, useRef, useState } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ActivityTab } from "../components/ops/ActivityTab";
import { InsightsTab } from "../components/ops/InsightsTab";
import { JobsTab } from "../components/ops/JobsTab";
import { OPS_TABS, OpsTabBar } from "../components/ops/OpsTabBar";
import { OverviewTab } from "../components/ops/OverviewTab";
import { PeopleTab } from "../components/ops/PeopleTab";
import type { ErpDelivery } from "../core/api";
import { addSample, sampleMs } from "../core/latency";
import { addRow, fromRecent, toTraceRow, type TraceRow } from "../core/trace";
import { useDashboard } from "../core/useDashboard";
import { useLiveTick } from "../core/useLiveTick";
import { useJobs } from "../hooks";
import { useServices } from "../services";

const TITLES: Record<string, string> = Object.fromEntries(
  OPS_TABS.map((tab) => [tab.to, tab.label]),
);

export function Ops() {
  const api = useServices()?.api;
  const location = useLocation();
  const [rows, setRows] = useState<TraceRow[]>([]);
  const [history, setHistory] = useState<TraceRow[]>([]);
  const [historyFailed, setHistoryFailed] = useState(false);
  const [reloadHistory, setReloadHistory] = useState(0);
  const [samples, setSamples] = useState<number[]>([]);
  const nextId = useRef(0);
  const {
    tick,
    status,
    reload: bump,
  } = useLiveTick((event) => {
    // Agent action rows have their own timeline, so they stay out of this event list.
    if (event.event !== "agent.action")
      setRows((old) => addRow(old, toTraceRow(nextId.current++, event)));
    const ms = event.event === "latency.sample" ? sampleMs(event) : null;
    if (ms !== null) setSamples((old) => addSample(old, ms));
  });
  const dashboard = useDashboard(tick);
  const ops = dashboard.data?.ops ?? null;
  const jobs = useJobs(tick);
  const [deliveries, setDeliveries] = useState<ErpDelivery[]>([]);
  const erpOpen = (ops?.erp_failed ?? 0) + (ops?.erp_stuck ?? 0);
  useEffect(() => {
    if (!api?.listErpDeliveries || erpOpen === 0) return;
    let active = true;
    api
      .listErpDeliveries("all", 50)
      .then((rows) => active && setDeliveries(Array.isArray(rows) ? rows : []))
      .catch(() => active && setDeliveries([]));
    return () => {
      active = false;
    };
  }, [api, erpOpen, tick]);

  // The decisions from before this page was opened, newest first. Live events are added above.
  useEffect(() => {
    if (!api?.listRecentEvents) return;
    let active = true;
    api
      .listRecentEvents()
      .then((recent) => {
        if (!active) return;
        setHistory(recent.map((row, i) => fromRecent(-(i + 1), row)));
        setHistoryFailed(false);
      })
      .catch(() => {
        if (active) setHistoryFailed(true);
      });
    return () => {
      active = false;
    };
  }, [api, reloadHistory]);

  const title = TITLES[location.pathname.replace(/\/$/, "")] ?? "Operations";

  return (
    <main className="ops ops-page">
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          <p className="sub" role="status">
            <span className="live-status">
              <span
                className={`dot ${status === "open" ? "on" : status === "closed" ? "off" : ""}`}
                aria-hidden="true"
              />
              Live updates:{" "}
              {status === "open"
                ? "connected"
                : status === "connecting"
                  ? "connecting"
                  : "disconnected"}
            </span>
          </p>
        </div>
      </div>
      <Routes>
        <Route
          index
          element={
            <OverviewTab
              ops={ops}
              loading={!dashboard.data && !dashboard.error}
              failed={!ops}
              deliveries={erpOpen > 0 ? deliveries : []}
              onRetry={bump}
            />
          }
        />
        <Route
          path="jobs"
          element={
            api ? (
              <JobsTab
                api={api}
                jobs={jobs.data ?? []}
                tick={tick}
                onChanged={() => {
                  bump();
                  setReloadHistory((n) => n + 1);
                }}
              />
            ) : null
          }
        />
        <Route
          path="people"
          element={api ? <PeopleTab api={api} health={ops?.team_health ?? null} /> : null}
        />
        <Route
          path="insights"
          element={
            <InsightsTab
              ops={ops}
              loading={!dashboard.data && !dashboard.error}
              failed={!ops}
              onRetry={bump}
            />
          }
        />
        <Route
          path="activity"
          element={
            <ActivityTab
              rows={[...rows, ...history]}
              samples={samples}
              api={api}
              historyFailed={historyFailed}
              onReset={() => {
                bump();
                setReloadHistory((n) => n + 1);
              }}
            />
          }
        />
        <Route path="*" element={<Navigate to="/ops" replace />} />
      </Routes>
      <OpsTabBar />
    </main>
  );
}
