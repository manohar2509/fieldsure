import type { ApprovalItem } from "../../core/api";
import type { Copy } from "../../core/copy";
import { ageBand, ageLabel, secondsSince } from "../../core/dashboard";
import { formatRupeesShort } from "../../core/money";
import { Chip, type Tone } from "../ui/Chip";
import { identity, reasonChips } from "./managerModel";

const AGE_TONE: Record<ReturnType<typeof ageBand>, Tone> = {
  fresh: "neutral",
  waiting: "warn",
  late: "stop",
};

const MAX_CHIPS = 2;

// The requests waiting for this manager, oldest first: one summary line and one row per request.
// A row says where, who, how much, why it needs a person and how long it has waited. It decides
// nothing; opening a row shows the request. Rows are buttons, so the keyboard works as it does
// anywhere else.
export function QueueList({
  items,
  copy,
  now,
  nameOf,
  selectedKey,
  team,
  filter,
  onFilter,
  onPick,
}: {
  items: ApprovalItem[];
  copy: Copy;
  now: number;
  nameOf(id: string): string;
  selectedKey: string | null;
  team: { id: string; name: string }[];
  filter: string;
  onFilter(id: string): void;
  onPick(item: ApprovalItem): void;
}) {
  const oldest = items[0] ? secondsSince(items[0].requested_at, now) : null;
  return (
    <div className="mgr-list" role="region" aria-label={copy.mgrTitle(items.length)}>
      <p className="mgr-strip">
        <strong className="tnum">{copy.mgrx.waitingNow(items.length)}</strong>
        {oldest !== null && <span>{copy.mgrx.oldestIs(ageLabel(oldest))}</span>}
      </p>
      {team.length > 1 && (
        <label className="mgr-filter">
          <span className="visually-hidden">{copy.mgrx.filterLabel}</span>
          <select value={filter} onChange={(event) => onFilter(event.target.value)}>
            <option value="">{copy.mgrx.filterAll}</option>
            {team.map((member) => (
              <option key={member.id} value={member.id}>
                {member.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <ul className="mgr-rows">
        {items.map((item, index) => {
          const tech = nameOf(item.technician_id);
          const seconds = secondsSince(item.requested_at, now);
          const band = ageBand(seconds);
          const chips = reasonChips(copy, item, tech);
          const key = identity(item);
          return (
            <li key={key}>
              <button
                type="button"
                className={`mgr-row band-${band}${key === selectedKey ? " selected" : ""}${index === 0 && band !== "fresh" ? " oldest" : ""}`}
                aria-current={key === selectedKey ? "true" : undefined}
                onClick={() => onPick(item)}
              >
                <strong className="mgr-row-title">{item.client_name}</strong>
                <span className="mgr-row-amount tnum">{formatRupeesShort(item.total_paise)}</span>
                <span className="mgr-row-sub">
                  {tech} · {item.serial_no}
                </span>
                <Chip tone={AGE_TONE[band]}>{copy.mgrWaitingFor(Math.floor(seconds / 60))}</Chip>
                {chips.length > 0 && (
                  <span className="mgr-row-chips">
                    {chips.slice(0, MAX_CHIPS).map((chip) => (
                      <Chip key={chip.key} tone={chip.tone}>
                        {chip.text}
                      </Chip>
                    ))}
                    {chips.length > MAX_CHIPS && (
                      <Chip>{copy.mgrx.chipMore(chips.length - MAX_CHIPS)}</Chip>
                    )}
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
