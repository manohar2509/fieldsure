import { Link } from "react-router-dom";
import type { ApprovalItem } from "../../core/api";
import type { Copy } from "../../core/copy";
import { ageLabel, secondsSince, type TeamMember } from "../../core/dashboard";
import { formatRupeesShort } from "../../core/money";
import { Chip } from "../ui/Chip";
import { DataTable, type Column } from "../ui/DataTable";

// Who has work waiting for this manager: open jobs, the waiting count and amount, and how long the
// oldest request has waited. A technician with something waiting links to their requests.
export function TeamView({
  team,
  items,
  now,
  copy,
}: {
  team: TeamMember[];
  items: ApprovalItem[];
  now: number;
  copy: Copy;
}) {
  const oldestOf = (id: string) => {
    const mine = items.filter((item) => item.technician_id === id);
    return mine.length ? secondsSince(mine[0]!.requested_at, now) : null;
  };
  const columns: Column<TeamMember>[] = [
    {
      key: "tech",
      header: copy.dash.colTech,
      title: true,
      cell: (member) => (
        <>
          {member.name}
          {member.employee_code && <small className="muted"> · {member.employee_code}</small>}
        </>
      ),
    },
    {
      key: "open",
      header: copy.dash.colOpen,
      align: "end",
      cell: (member) => <span className="tnum">{member.open_jobs}</span>,
    },
    {
      key: "waiting",
      header: copy.dash.colWaiting,
      align: "end",
      cell: (member) =>
        member.waiting_count > 0 ? (
          <Chip tone="warn">
            {member.waiting_count}
            {member.waiting_paise !== null && ` · ${formatRupeesShort(member.waiting_paise)}`}
          </Chip>
        ) : (
          <Chip>{copy.mgrx.nothingWaiting}</Chip>
        ),
    },
    {
      key: "oldest",
      header: copy.mgrx.colOldest,
      cell: (member) => {
        const seconds = oldestOf(member.id);
        return seconds === null ? "-" : ageLabel(seconds);
      },
    },
    {
      key: "show",
      header: "",
      actions: true,
      cell: (member) =>
        member.waiting_count > 0 ? (
          <Link className="mgr-link" to={`/manager?tech=${encodeURIComponent(member.id)}`}>
            {copy.mgrx.showTheirs}
          </Link>
        ) : null,
    },
  ];
  return (
    <main className="manager mgr-page">
      <div className="page-head">
        <div>
          <h1>{copy.dash.team}</h1>
          <p className="sub">{copy.mgrx.teamSub(team.length)}</p>
        </div>
      </div>
      {team.length === 0 ? (
        <p className="muted">{copy.dash.teamNone}</p>
      ) : (
        <DataTable
          caption={copy.dash.team}
          columns={columns}
          rows={team}
          rowKey={(member) => member.id}
        />
      )}
    </main>
  );
}
