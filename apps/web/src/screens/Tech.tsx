import { useEffect, useReducer, useRef, useState } from "react";
import { FirstRun } from "../components/FirstRun";
import { DetailsSheet } from "../components/tech/DetailsSheet";
import { HomeView, isOpenJob } from "../components/tech/HomeView";
import { MenuSheet } from "../components/tech/MenuSheet";
import { Basket } from "../components/tech/Basket";
import { AppShell } from "../components/ui/AppShell";
import { EmptyState } from "../components/ui/EmptyState";
import { Skeleton } from "../components/ui/Skeleton";
import { SavedView } from "../components/tech/SavedView";
import { VoiceNotices } from "../components/tech/VoiceNotices";
import { WaitingView } from "../components/tech/WaitingView";
import { ReadbackCard } from "../components/ReadbackCard";
import { MicLevel } from "../components/MicLevel";
import { seconds } from "../core/latency";
import { VoiceBar, voiceStatus } from "../components/VoicePanel";
import { CopyProvider, useCopy, useLang } from "../copy";
import type { DispatchWorkOrder, JobSummary, WorkOrderTurn } from "../core/api";
import type { UserAccount } from "../core/auth";
import type { Lang } from "../core/copy";
import { toDraftModel } from "../core/draftModel";
import { firstRunDone, markFirstRunDone, usePrefs } from "../core/prefs";
import { ATTENTION_PHASES, stageOf, warehouseKinds } from "../core/techStage";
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

interface Props {
  user?: UserAccount;
  onUserUpdated?(user: UserAccount): void;
  onSignOut?(): void;
}

export function Tech(props: Props) {
  return (
    <CopyProvider language={props.user?.language ?? "en"}>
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
    if (voice.state.connection === "open") voice.setMode(prefs.micMode);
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
  const draft = useDraft(job.draft_id, tick);
  const context = useJobContext(job.work_order_id, tick);
  const api = services?.api;
  const turns = useResource<WorkOrderTurn[]>(
    api?.getJobTurns ? `turns:${job.work_order_id}` : null,
    () => (api?.getJobTurns ? api.getJobTurns(job.work_order_id) : Promise.resolve([])),
    tick,
  );
  const [details, setDetails] = useState(false);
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
  const operationId = draft.data ? `OP-${draft.data.draft_id}` : null;
  const receipt = useResource(
    services && stage === "saved" && operationId ? operationId : null,
    () => services!.api.getReceipt(operationId as string),
    tick,
  );
  const { state } = voice;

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
  const voiceProblem =
    state.errorCode !== null && !state.reconnecting && !state.gaveUp
      ? copy.micFix[state.errorCode]
      : null;

  return (
    <>
      {state.reconnecting && (
        <p className="banner" role="status">
          {copy.reconnecting}
        </p>
      )}
      {!online && (
        <p className="banner" role="status">
          {copy.noNetwork}
        </p>
      )}
      {online && !live && <p className="banner">{copy.liveUpdatesOff}</p>}
      {(job.status === "completed" || job.status === "cancelled") && stage !== "saved" && (
        <p className="banner" role="status">
          {job.status === "completed"
            ? "This work order is already completed."
            : "This work order is cancelled."}
        </p>
      )}
      <MicLevel
        state={state}
        copy={copy}
        waitingForManager={model?.phase === "AWAITING_APPROVAL"}
        statusText={state.sessionControl ? voiceStatus(voice, copy) : undefined}
      />
      {state.latencyMs !== null && state.connection === "open" && (
        <p className="muted reply-time" role="status">
          {copy.replyTime(seconds(state.latencyMs))}
        </p>
      )}
      <VoiceNotices refusal={state.refusal} copy={copy} />
      {voiceProblem && (
        <p className="error" role="alert">
          {voiceProblem}
        </p>
      )}
      {needsTap && (
        <p className="banner" role="status">
          {copy.voiceFailed}
        </p>
      )}
      {(context.error || draft.error) && (
        <p className="error" role="alert">
          {draft.error ?? context.error}
        </p>
      )}

      {draftLoading && (
        <p className="banner" role="status">
          {copy.restoring}
        </p>
      )}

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
          onNext={onBack}
          onStart={() => voice.start(job.work_order_id)}
          onDetails={() => setDetails(true)}
        />
      )}

      {!draftLoading && stage === "waiting" && model && (
        <>
          <WaitingView draft={model} copy={copy} />
          <VoiceBar voice={voice} copy={copy} workOrderId={job.work_order_id} />
        </>
      )}

      {!draftLoading && stage === "approved" && (
        <>
          <div className="tech-scroll">
            <h2 aria-live="polite">{copy.managerYes}</h2>
            <p className="muted">{copy.listenWait}</p>
          </div>
          <VoiceBar voice={voice} copy={copy} workOrderId={job.work_order_id} />
        </>
      )}

      {!draftLoading && (stage === "basket" || stage === "ready") && (
        <>
          <div className="tech-scroll">
            {rejected && (
              <div className="banner banner-stop" role="status">
                <strong>
                  <span aria-hidden="true">✕ </span>
                  {copy.managerNo}
                </strong>
                <p>{copy.managerNoNext}</p>
              </div>
            )}
            {model?.voidedApproval && stage === "basket" && (
              <div className="banner" role="status">
                <strong>
                  <span aria-hidden="true">⚠ </span>
                  {copy.approvalChanged}
                </strong>
                <p>{copy.approvalVoid}</p>
              </div>
            )}
            {stage === "basket" && model ? (
              <>
                <h2>{model.kind === "cancel" ? copy.cancelHeading : copy.writing}</h2>
                <Basket draft={model} kinds={kinds} copy={copy} />
                <p className="muted">{copy.wrongHint}</p>
              </>
            ) : (
              <div className="listening">
                <h2>{copy.ready}</h2>
                <p className="example">{copy.example}</p>
                <p className="muted">{copy.nothingYet}</p>
              </div>
            )}
            {state.transcript.length > 0 && (
              <ol className="transcript" aria-label={copy.conversation}>
                {state.transcript.slice(-2).map((line, index) => (
                  <li key={index} className={`bubble ${line.role === "user" ? "user" : "agent"}`}>
                    <span className="bubble-who">
                      {line.role === "user" ? copy.you : copy.agent}
                    </span>
                    {line.text}
                  </li>
                ))}
              </ol>
            )}
            {turns.data && turns.data.length > 0 && (
              <details className="fold conversation-fold">
                <summary>Recent conversation ({turns.data.length})</summary>
                <ul className="conversation-list">
                  {turns.data.slice(-6).map((t) => (
                    <li key={t.id} className={`bubble ${t.speaker === "user" ? "user" : "agent"}`}>
                      <span className="bubble-who">
                        {t.speaker === "user" ? copy.you : copy.agent}
                      </span>
                      {t.text}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
          <VoiceBar voice={voice} copy={copy} workOrderId={job.work_order_id} />
        </>
      )}

      {details && (
        <DetailsSheet
          copy={copy}
          receipt={receipt.data}
          context={context.data}
          onClose={() => setDetails(false)}
        />
      )}
    </>
  );
}
