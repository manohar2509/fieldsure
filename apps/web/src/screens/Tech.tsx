import { useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import { FirstRun } from "../components/FirstRun";
import { DetailsSheet } from "../components/tech/DetailsSheet";
import { HomeView, isOpenJob } from "../components/tech/HomeView";
import { MenuSheet } from "../components/tech/MenuSheet";
import { ActionBar } from "../components/tech/ActionBar";
import { Icon } from "../components/ui/Icon";
import { AttentionCard } from "../components/tech/AttentionCard";
import { Basket, useLineChanges } from "../components/tech/Basket";
import { ConversationSheet } from "../components/tech/ConversationSheet";
import { JobInfo } from "../components/tech/JobInfo";
import { StageSteps } from "../components/tech/StageSteps";
import { AppShell } from "../components/ui/AppShell";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { SavedView } from "../components/tech/SavedView";
import { RecoveryCard, StoppedCard } from "../components/tech/RecoveryCard";
import { HeardLine, VoiceNotices } from "../components/tech/VoiceNotices";
import { WaitingView } from "../components/tech/WaitingView";
import { StatusLine } from "../components/tech/StatusLine";
import { ReadbackCard } from "../components/ReadbackCard";
import { LiveBand } from "../components/tech/LiveBand";
import { VoiceBar } from "../components/VoicePanel";
import { CopyProvider, useCopy, useLang } from "../copy";
import type { AgentAction, DispatchWorkOrder, JobSummary, WorkOrderTurn } from "../core/api";
import type { UserAccount } from "../core/auth";
import type { Lang } from "../core/copy";
import { toDraftModel, type DraftModel } from "../core/draftModel";
import { refusalView } from "../core/refusals";
import { buildTimeline, clockOf, latestEvent } from "../core/techTimeline";
import { firstRunDone, markFirstRunDone, usePrefs } from "../core/prefs";
import {
  ATTENTION_PHASES,
  partsToCollect,
  partsWaiting,
  stageOf,
  warehouseKinds,
  type Stage,
} from "../core/techStage";
import {
  useCueOnChange,
  useCuePlayer,
  useDraft,
  useJobContext,
  useJobs,
  useOnline,
  useReloadTick,
  useResource,
  useWakeLock,
} from "../hooks";
import { useServices } from "../services";
import { useVoice, type VoiceHandle } from "../voice/useVoice";
import { MIC_PROBLEMS } from "../voice/voiceState";

interface Props {
  user?: UserAccount;
  onUserUpdated?(user: UserAccount): void;
  onSignOut?(): void;
}

export function Tech(props: Props) {
  return (
    <CopyProvider language={props.user?.language ?? "en"} role="technician">
      <TechScreen {...props} />
    </CopyProvider>
  );
}

function TechScreen({ user, onUserUpdated, onSignOut }: Props) {
  const api = useServices()?.api;
  const copy = useCopy();
  const lang = useLang();
  const prefs = usePrefs();
  const { tick, status } = useReloadTick();
  const [refresh, reload] = useReducer((n: number) => n + 1, 0);
  const jobs = useJobs(tick + refresh);
  const available = useResource<DispatchWorkOrder[]>(
    api?.listAvailableJobs ? "available-jobs" : null,
    () => (api?.listAvailableJobs ? api.listAvailableJobs() : Promise.resolve([])),
    tick + refresh,
  );
  const [claimingId, setClaimingId] = useState<string | null>(null);
  const [claimError, setClaimError] = useState<string | null>(null);
  const voice = useVoice();
  const languagePending = useRef(false);
  const [languageSaving, setLanguageSaving] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const [menu, setMenu] = useState(false);
  const [autoOpened, setAutoOpened] = useState(false);
  const [welcomed, setWelcomed] = useState(() => !user || firstRunDone(user.id));

  useWakeLock(voice.active);

  // Noise and interaction mode are independent device choices.
  const lastMode = useRef(prefs.micMode);
  useEffect(() => {
    if (lastMode.current === prefs.micMode) return;
    lastMode.current = prefs.micMode;
    // Also update a connecting controller: its hello must use the latest choice.
    voice.setMode(prefs.micMode);
  }, [prefs.micMode, voice]);

  // One open job that needs the technician (a decision, an answer) opens by itself, once.
  const list = jobs.data;
  const onlyOpen = list?.filter(isOpenJob);
  const attention =
    onlyOpen?.length === 1 && ATTENTION_PHASES.includes(onlyOpen[0]?.phase ?? "")
      ? onlyOpen[0]
      : undefined;
  if (!autoOpened && attention) {
    setAutoOpened(true);
    setChosen(attention.work_order_id);
  }

  const job = list?.find((j) => j.work_order_id === chosen) ?? null;

  function open(workOrderId: string) {
    setChosen(workOrderId);
  }

  function back() {
    voice.stop();
    setChosen(null);
  }

  async function changeLanguage(language: Lang) {
    if (!api?.updatePreferences) throw new Error("Preferences unavailable");
    if (languagePending.current) throw new Error("A language change is already being saved");
    languagePending.current = true;
    setLanguageSaving(true);
    try {
      await voice.refreshAfter(async () => {
        const updated = await api.updatePreferences!({ language });
        onUserUpdated?.(updated);
      });
    } finally {
      languagePending.current = false;
      setLanguageSaving(false);
    }
  }

  function signOut() {
    voice.stop();
    onSignOut?.();
  }

  const shell = {
    frame: "phone" as const,
    className: "density-comfortable",
    copy,
    user: user && {
      name: user.name,
      roleLabel: copy.technician,
      languageLabel: copy.languageName[lang],
    },
    onSettings: () => setMenu(true),
    onSignOut: signOut,
    menu: user ? undefined : { label: copy.menu, onClick: () => setMenu(true) },
  };

  const menuSheet = menu && (
    <MenuSheet
      copy={copy}
      language={lang}
      prefs={prefs}
      canChangeLanguage={!!user && !!api?.updatePreferences}
      languageSaving={languageSaving}
      onLanguage={changeLanguage}
      onSignOut={signOut}
      onClose={() => setMenu(false)}
    />
  );

  if (!welcomed && user) {
    return (
      <AppShell {...shell}>
        <main className="tech">
          <FirstRun
            name={user.name}
            copy={copy}
            languageSaving={languageSaving}
            onLanguage={changeLanguage}
            onDone={() => {
              markFirstRunDone(user.id);
              setWelcomed(true);
            }}
          />
          {menuSheet}
        </main>
      </AppShell>
    );
  }

  return (
    <AppShell
      {...shell}
      back={job ? { label: copy.backToJobs, onClick: back } : undefined}
      title={job?.client_name}
      subtitle={job ? `${job.serial_no} · ${copy.jobNumber(job.work_order_id)}` : undefined}
    >
      <main className="tech">
        {job ? (
          <JobScreen
            key={job.work_order_id}
            job={job}
            voice={voice}
            tick={tick + refresh}
            live={status === "open"}
            confirmAllowed={!languageSaving}
            reload={reload}
            onBack={back}
          />
        ) : (
          <>
            <h1 className="tech-greeting">{user ? copy.greeting(user.name) : copy.appName}</h1>
            {jobs.error && !list && (
              <div className="tech-scroll">
                <EmptyState
                  icon="warning"
                  title={copy.home.loadFailed}
                  action={
                    <button type="button" onClick={reload}>
                      {copy.tryAgain}
                    </button>
                  }
                />
              </div>
            )}
            {jobs.error && list && (
              <p className="error" role="alert">
                {jobs.error}
              </p>
            )}
            {!list && !jobs.error && (
              <div className="tech-scroll">
                <Skeleton
                  lines={3}
                  onRetry={reload}
                  failedText={copy.ui.skeletonFailed}
                  retryLabel={copy.ui.retry}
                />
              </div>
            )}
            {status === "closed" && <p className="banner">{copy.liveUpdatesOff}</p>}
            {list && (
              <HomeView
                jobs={list}
                availableJobs={available.data ?? undefined}
                claimingId={claimingId}
                claimError={claimError}
                copy={copy}
                onOpen={open}
                onStart={(id) => {
                  open(id);
                  voice.start(id);
                }}
                onClaim={(id) => {
                  if (!api?.claimJob) return;
                  setClaimingId(id);
                  setClaimError(null);
                  void api
                    .claimJob(id)
                    .then(() => reload())
                    .catch((err) =>
                      setClaimError(err instanceof Error ? err.message : "Could not claim job"),
                    )
                    .finally(() => setClaimingId(null));
                }}
              />
            )}
          </>
        )}
        {menuSheet}
      </main>
    </AppShell>
  );
}

// Seconds since the draft started waiting for a manager, on this phone's clock. One counter feeds
// the live band and the waiting card, so they never disagree.
function useWaitingSeconds(active: boolean): number {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (!active) return;
    const started = Date.now();
    const timer = setInterval(() => setCount(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => {
      clearInterval(timer);
      setCount(0);
    };
  }, [active]);
  return active ? count : 0;
}

// True while the order is back on screen because a change closed a read-back that was open for an
// earlier version. It remembers the version a read-back was last shown for, so a brief step in
// between does not hide it, and clears when the order moves on to another step.
function useReadbackStopped(model: DraftModel | null, stage: Stage): boolean {
  const [shown, setShown] = useState<{ id: string; version: number } | null>(null);
  // State adjusted while rendering, so no effect has to set it.
  if (model && stage === "decide") {
    if (shown?.id !== model.draftId || shown.version !== model.version) {
      setShown({ id: model.draftId, version: model.version });
    }
  } else if (shown && (!model || (stage !== "basket" && stage !== "approved"))) {
    setShown(null);
  }
  return (
    stage === "basket" && !!model && shown?.id === model.draftId && model.version > shown.version
  );
}

function JobScreen({
  job,
  voice,
  tick,
  live,
  confirmAllowed,
  reload,
  onBack,
}: {
  job: JobSummary;
  voice: VoiceHandle;
  tick: number;
  live: boolean;
  confirmAllowed: boolean;
  reload(): void;
  onBack(): void;
}) {
  const services = useServices();
  const copy = useCopy();
  const online = useOnline();
  const [infoNow] = useState(Date.now);
  const draft = useDraft(job.draft_id, tick);
  const context = useJobContext(job.work_order_id, tick);
  const api = services?.api;
  const turns = useResource<WorkOrderTurn[]>(
    api?.getJobTurns ? `turns:${job.work_order_id}` : null,
    () => (api?.getJobTurns ? api.getJobTurns(job.work_order_id) : Promise.resolve([])),
    tick,
  );
  const actions = useResource<AgentAction[]>(
    api?.getJobActions ? `actions:${job.work_order_id}` : null,
    () => (api?.getJobActions ? api.getJobActions(job.work_order_id) : Promise.resolve([])),
    tick,
  );
  const [details, setDetails] = useState(false);
  const [moreNoticesOpen, setMoreNoticesOpen] = useState(false);
  // The time the conversation was opened, which decides whether its first day reads "Today".
  const [chat, setChat] = useState<number | null>(null);
  const timeline = useMemo(
    () => buildTimeline(turns.data ?? [], actions.data ?? []),
    [turns.data, actions.data],
  );
  const messageCount = timeline.filter((item) => item.kind === "message").length;
  const sentTime = latestEvent(actions.data ?? [], "sent");
  const savedTime = latestEvent(actions.data ?? [], "saved");
  const model = draft.data ? toDraftModel(draft.data) : null;
  const stage = stageOf(model, !!draft.data?.confirmation);
  // A draft kept from an earlier visit is shown at once only when it is the one the job list
  // describes. Otherwise it is older than the server, and showing it first would flip the screen.
  // Until the answer comes, say so instead of showing "nothing written" or an old state.
  const trusted =
    !!draft.data &&
    (draft.fresh || (draft.data.version === job.draft_version && draft.data.phase === job.phase));
  const draftLoading = !!job.draft_id && !trusted && !draft.error;

  // The server closes a confirmation window by the clock and publishes nothing when it does.
  // Ask again just after the time, so the screen follows the server instead of staying on a
  // window that is already shut.
  const windowEnds = draft.data?.confirmation?.expires_at;
  useEffect(() => {
    if (!windowEnds) return;
    const wait = Date.parse(windowEnds) - Date.now() + 500;
    if (!Number.isFinite(wait)) return;
    const timer = setTimeout(reload, Math.max(wait, 500));
    return () => clearTimeout(timer);
  }, [windowEnds, reload]);
  const kinds = warehouseKinds(context.data);
  const toCollect = partsToCollect(context.data, kinds);
  const [collecting, setCollecting] = useState<"idle" | "busy" | "error">("idle");
  const onCollect = () => {
    const version = context.data?.work_order_version;
    if (!api?.collectParts || version === undefined) return;
    setCollecting("busy");
    api
      .collectParts(job.work_order_id, version)
      .then(() => setCollecting("idle"))
      .catch(() => setCollecting("error"))
      .finally(reload);
  };
  const operationId = draft.data ? `OP-${draft.data.draft_id}` : null;
  const receipt = useResource(
    services && stage === "saved" && operationId ? operationId : null,
    () => services!.api.getReceipt(operationId as string),
    tick,
  );
  const { state } = voice;
  const changes = useLineChanges(model, copy);
  const stopped = useReadbackStopped(model, stage);
  const waitingSeconds = useWaitingSeconds(stage === "waiting");

  const cues = useCuePlayer();
  useCueOnChange(
    {
      phase: model?.phase ?? null,
      confirmationState: draft.data?.confirmation?.state ?? null,
      lastDecision: model?.lastDecision ?? null,
      voiceOpen: state.connection === "open",
      problem:
        state.errorCode !== null || state.tapReason !== null || state.reconnecting || state.gaveUp,
    },
    cues,
    state.modelSpeaking,
  );

  // A no counts for the version it answered. After a correction the banner goes.
  const rejected =
    model?.phase === "DRAFTING" &&
    !!draft.data?.approvals.some(
      (a) => a.decision === "rejected" && !a.superseded && a.version === draft.data?.version,
    );
  const needsTap = state.tapReason !== null && !!model;
  // When the tries ran out, a microphone cause still names the microphone.
  const failure = state.gaveUp
    ? state.errorCode !== null && MIC_PROBLEMS.includes(state.errorCode)
      ? state.errorCode
      : "gaveUp"
    : state.errorCode !== null && !state.reconnecting
      ? state.errorCode
      : null;

  // The blocks above the order: one at a time, the rest counted.
  const voided = !!model?.voidedApproval && stage === "basket";
  const attns = [stopped && "stopped", rejected && "rejected", voided && "voided"].filter(
    Boolean,
  ) as ("stopped" | "rejected" | "voided")[];
  const attn = attns[0] ?? null;
  const attnMore = Math.max(0, attns.length - 1);
  const rejectedAt = draft.data?.approvals.find(
    (a) => a.decision === "rejected" && !a.superseded && a.version === draft.data?.version,
  )?.decided_at;
  const heard = [...state.transcript].reverse().find((l) => l.role === "user");
  const heardText = heard?.text ?? "";
  const heardAt = heard?.at ?? null;

  // One notice at a time, the most urgent first. The rest wait behind it and are counted. Connection
  // news comes last, because the state strip already says "Reconnecting".
  const notices: { key: string; node: ReactNode }[] = [];
  if (failure) notices.push({ key: "failure", node: <RecoveryCard kind={failure} copy={copy} /> });
  if (!failure && state.sessionControl)
    notices.push({
      key: "stopped",
      node: <StoppedCard control={state.sessionControl} reason={state.sessionReason} copy={copy} />,
    });
  if (state.refusal && refusalView(state.refusal.code))
    notices.push({ key: "refusal", node: <VoiceNotices refusal={state.refusal} copy={copy} /> });
  if (needsTap)
    notices.push({
      key: "tap",
      node: (
        <p className="banner" role="status">
          {copy.voiceFailed}
        </p>
      ),
    });
  if (context.error || draft.error)
    notices.push({
      key: "error",
      node: (
        <p className="error" role="alert">
          {draft.error ?? context.error}
        </p>
      ),
    });
  if (state.reconnecting)
    notices.push({ key: "reconnecting", node: <p className="banner">{copy.job.reconnectBody}</p> });
  if (!online)
    notices.push({
      key: "offline",
      node: (
        <p className="banner" role="status">
          {copy.noNetwork}
        </p>
      ),
    });
  if (online && !live)
    notices.push({ key: "liveoff", node: <p className="banner">{copy.liveUpdatesOff}</p> });
  if ((job.status === "completed" || job.status === "cancelled") && stage !== "saved")
    notices.push({
      key: "closed",
      node: (
        <p className="banner" role="status">
          {job.status === "completed"
            ? "This work order is already completed."
            : "This work order is cancelled."}
        </p>
      ),
    });
  const [notice, ...queued] = notices;

  return (
    <>
      <div className="job-head">
        <StageSteps
          stage={stage}
          copy={copy}
          back={rejected || (!!model?.voidedApproval && stage === "basket")}
          sentAt={sentTime === null ? undefined : clockOf(sentTime)}
          savedAt={savedTime === null ? undefined : clockOf(savedTime)}
        />
        <LiveBand
          voice={state}
          copy={copy}
          waitingForManager={stage === "waiting"}
          readback={stage === "decide"}
          waitingSeconds={waitingSeconds}
          messages={messageCount}
          onChat={() => setChat(Date.now())}
        />
      </div>
      <JobInfo job={job} copy={copy} now={infoNow} open={stage === "ready"} />
      {notice && (
        <div className="fault-card" data-testid="fault-tray">
          {notice.node}
          {queued.length > 0 && (
            <details
              className="fault-more"
              open={moreNoticesOpen}
              onToggle={(e) => setMoreNoticesOpen(e.currentTarget.open)}
            >
              <summary>{copy.job.moreNotices(queued.length)}</summary>
              {moreNoticesOpen && (
                <div className="fault-more-list">
                  {queued.map((item) => (
                    <div key={item.key}>{item.node}</div>
                  ))}
                </div>
              )}
            </details>
          )}
        </div>
      )}

      {draftLoading && (
        <p className="banner" role="status">
          {copy.restoring}
        </p>
      )}

      {!draftLoading && stage !== "ready" && <StatusLine draft={model} copy={copy} />}

      {!draftLoading && stage === "decide" && draft.data && (
        <ReadbackCard
          key={`${draft.data.draft_id}:${draft.data.version}:${draft.data.confirmation?.expires_at ?? "none"}`}
          draft={draft.data}
          connected={live && confirmAllowed && !draft.error}
          context={context.data}
          onConfirmed={reload}
          onTick={() => cues.play("tick", { speaking: state.modelSpeaking })}
        />
      )}

      {!draftLoading && stage === "saved" && model && (
        <SavedView
          draft={model}
          context={context.data}
          receipt={receipt.data}
          kinds={kinds}
          copy={copy}
          voiceActive={voice.active}
          waiting={partsWaiting(context.data)}
          collect={{
            parts: toCollect,
            busy: collecting === "busy",
            error: collecting === "error",
            onCollect,
          }}
          onNext={onBack}
          onStart={() => voice.start(job.work_order_id)}
          onDetails={() => setDetails(true)}
        />
      )}

      {!draftLoading && stage === "waiting" && model && (
        <>
          <WaitingView
            draft={model}
            copy={copy}
            kinds={kinds}
            seconds={waitingSeconds}
            onOtherJob={voice.active ? onBack : undefined}
          />
          {voice.active ? (
            <VoiceBar voice={voice} copy={copy} workOrderId={job.work_order_id} />
          ) : (
            <ActionBar>
              <button type="button" className="primary" onClick={onBack}>
                {copy.job.otherJob}
              </button>
            </ActionBar>
          )}
        </>
      )}

      {!draftLoading && stage === "approved" && (
        <>
          <div className="tech-scroll">
            <h2 aria-live="polite">{copy.managerYes}</h2>
            <p className="muted">{voice.active ? copy.approvedListening : copy.approvedNext}</p>
            {model && <Basket draft={model} kinds={kinds} copy={copy} />}
          </div>
          <VoiceBar voice={voice} copy={copy} workOrderId={job.work_order_id} />
        </>
      )}

      {!draftLoading && (stage === "basket" || stage === "ready") && (
        <>
          <div className="tech-scroll">
            {attn === "stopped" && (
              <div className="attn" role="status">
                <h3>
                  <Icon name="alert" size={18} />
                  {copy.job.readbackStoppedTitle}
                </h3>
                <p>{copy.job.readbackStoppedBody(model?.version ?? 0)}</p>
              </div>
            )}
            {attn === "rejected" && (
              <div className="attn attn-stop" role="status">
                <h3>
                  <Icon name="close" size={18} />
                  {copy.managerNo}
                  {rejectedAt && ` · ${clockOf(rejectedAt)}`}
                </h3>
                {model?.rejectionNote && (
                  <blockquote className="manager-note">{model.rejectionNote}</blockquote>
                )}
                <p>{copy.managerNoNext}</p>
              </div>
            )}
            {attn === "voided" && (
              <div className="attn" role="status">
                <h3>
                  <Icon name="alert" size={18} />
                  {copy.approvalChanged}
                </h3>
                <p>{copy.approvalVoid}</p>
              </div>
            )}
            {attnMore > 0 && <p className="muted more-notices">{copy.job.moreNotices(attnMore)}</p>}
            {stage === "basket" && model ? (
              <>
                <h2 className="section-label">
                  {model.kind === "cancel" ? copy.cancelHeading : copy.writing}
                </h2>
                <Basket draft={model} kinds={kinds} copy={copy} changes={changes} />
                <AttentionCard draft={model} kinds={kinds} copy={copy} />
                <p className="muted">{copy.wrongHint}</p>
              </>
            ) : (
              <div className="listening">
                <h2>{copy.ready}</h2>
                <p className="example">{copy.example}</p>
                <p className="muted">{copy.nothingYet}</p>
              </div>
            )}
            {!state.refusal && <HeardLine copy={copy} text={heardText} at={heardAt} />}
          </div>
          <VoiceBar voice={voice} copy={copy} workOrderId={job.work_order_id} />
        </>
      )}

      {chat !== null && (
        <ConversationSheet
          items={timeline}
          copy={copy}
          now={chat}
          latencyMs={state.latencyMs}
          onClose={() => setChat(null)}
        />
      )}

      {details && (
        <DetailsSheet
          copy={copy}
          workOrderId={job.work_order_id}
          tick={tick}
          receipt={receipt.data}
          context={context.data}
          onClose={() => setDetails(false)}
        />
      )}
    </>
  );
}
