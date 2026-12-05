# Shared UI components (foundation)

All live in `apps/web/src/components/ui/`, use tokens only, and have tests next to them. Props are stable: add, do not rename. The role sessions (technician, manager, Ops) reuse these and do not write a second copy.

## AppShell

One header and one layout for all roles. The role screen is the children. Identity and navigation only in the header.

```tsx
<AppShell
  frame="wide"                       // "phone" = centred 34 rem column (technician)
  copy={copy}
  user={{ name, roleLabel, languageLabel }}   // avatar menu with Sign out
  onSignOut={...}
  onSettings={...}                   // optional item in the avatar menu
  nav={[{ to: "/ops", label: "Operations" }]} // tabs in the header
  back={{ label, onClick }} title="Aurora Mall" subtitle="SN-1 · Job 4412"  // technician on a job
  trailing={<LiveState compact ... />}        // small state before the avatar
>
  <main className="ops">...</main>
</AppShell>
```

The technician screen renders its own `AppShell` (the header depends on the chosen job). Manager and Ops are wrapped in `App.tsx`. Ops tabs: pass more items to `nav`.

## LiveState

Driven by the real voice reducer. `liveStateOf` picks one of ten names; the word, icon and colour role come from the name.

```tsx
const name = liveStateOf({ voice: voice.state, userSpeaking, checking, waitingForManager, readback });
<LiveState state={name} copy={copy} level={micLevel} waitingSeconds={s} />   // band
<LiveState state={name} copy={copy} compact />                                // header dot
const { isListening, isBusy, isBlocked, isFinished } = liveStateFlags(name, voice.state);
```

Each flag you pass must come from a real signal (voice detector, a tool in flight, the draft phase). Precedence: reconnecting, failed, connecting, mic off, read-back, waiting, speaking, hearing, checking, listening.

## Chip, EmptyState, Skeleton, Toast

- `<Chip tone="neutral|ok|warn|stop|info|speak">Manager review pending</Chip>`: words carry the meaning.
- `<EmptyState icon title action>next sentence</EmptyState>`: say what is true, what happens next, one action.
- `<Skeleton lines onRetry failedText retryLabel />`: nothing for 200 ms, then lines; with `onRetry` it becomes an error with a retry after 8 s. Flat grey under reduced motion.
- `useToasts()` and `<ToastRegion>`: 5 s, pause on hover, focus and hidden tab. Information and success only, never for a pending approval, read-back or a stale version.

## RiskBadge

```tsx
<RiskBadge level="review" reasons={[{ text: "This part was replaced recently", rule: "repeat_repair" }]} copy={copy} />
```

`level` is the server's severity. There is no score prop, on purpose.

## LimitMeter

```tsx
<LimitMeter totalPaise={640000} totalLabel="This order" format={formatRupees}
  marks={[{ label: "Your limit", paise: 300000 }, { label: "Client limit", paise: 1000000 }]} />
```

Marks are labelled with word and amount next to the mark. The part over the lowest mark is hatched and red. Integer paise only. `CapBar` still exists; swap it when the manager screen is reworked.

## ApprovalSheet and ReadbackCardShell

Shells, props only, no fetching. `ApprovalSheet` is built on `Sheet` (focus on the close control, Escape closes, focus returns). Pass `versionKey` (`${draftId}:${version}`): when it changes while open, Approve is off for 1 s. `stale` shows the banner that stays until `onSeeNew`. `ReadbackCardShell` never animates and has a 2 px green border; pass the server's lines through unchanged and `ring={<ConfirmRing .../>}`. The existing `ReadbackCard` (with the arming logic) is untouched; it should render `ReadbackCardShell` when the technician session reworks it.

## ActionTimeline

Not rebuilt. It exists from the action-view work (`components/ActionTimeline.tsx`, `GET /v1/jobs/{wo}/actions`) and takes the new tokens.
