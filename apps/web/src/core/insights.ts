// The one-sentence point of each chart on the Ops Insights tab. The server's counts are the only
// input; nothing here decides or computes money.

import { ageLabel, type OpsDashboard } from "./dashboard";
import { seconds } from "./latency";
import { formatRupeesShort } from "./money";

// A width for a bar, 0 to 100. Drawing only: the numbers beside the bar are the server's.
export function share(part: number, whole: number): number {
  if (!Number.isFinite(part) || !Number.isFinite(whole) || whole <= 0 || part <= 0) return 0;
  return Math.min(100, (part / whole) * 100);
}

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);

export function waitingSentence(waiting: OpsDashboard["waiting_on_manager"]): string {
  const { count, bands } = waiting;
  if (count === 0) return "Nothing is waiting for a manager.";
  if (bands.over_15_min === count)
    return count === 1
      ? "The 1 request has waited over 15 minutes."
      : `All ${count} requests have waited over 15 minutes.`;
  return `${count} ${plural(count, "request is", "requests are")} waiting, ${bands.over_15_min} for over 15 minutes.`;
}

export function erpSentence(erp: OpsDashboard["erp"]): string {
  if (erp.failed === 0 && erp.pending === 0)
    return `All ${erp.synced} updates reached the office system.`;
  const parts: string[] = [];
  if (erp.failed > 0) parts.push(`${erp.failed} failed`);
  if (erp.pending > 0) parts.push(`${erp.pending} pending`);
  const oldest =
    erp.pending > 0 && erp.oldest_pending_seconds !== null
      ? `, the oldest pending ${ageLabel(erp.oldest_pending_seconds)}`
      : "";
  return `${parts.join(" and ")}${oldest}.`;
}

export function voiceSentence(voice: OpsDashboard["voice"]): string {
  const { samples, p50_ms, p90_ms } = voice.reply_latency_24h;
  if (samples === 0 || p50_ms === null) return "No replies were measured in the last 24 hours.";
  const slow = p90_ms === null ? "" : `, 9 in 10 under ${seconds(p90_ms)}`;
  return `Replies take about ${seconds(p50_ms)}${slow}.`;
}

export function stockSentence(rows: OpsDashboard["stock_risk"]): string {
  if (rows.length === 0) return "Every van and depot can serve a request.";
  const out = rows.filter((row) => row.status === "out").length;
  const low = rows.length - out;
  const outText = `${out} ${plural(out, "part is", "parts are")} out`;
  if (low === 0) return `${outText}.`;
  const lowText = `${low} more ${plural(low, "is", "are")} below what one repair may take`;
  return out === 0
    ? `${low} ${plural(low, "part is", "parts are")} below what one repair may take.`
    : `${outText}, ${lowText}.`;
}

export function valueSentence(rows: OpsDashboard["value_by_client_30d"]): string {
  if (rows.length === 0) return "Nothing was authorised in 30 days.";
  const total = rows.reduce((sum, row) => sum + row.authorised_paise, 0);
  const jobs = rows.reduce((sum, row) => sum + row.jobs, 0);
  return `${formatRupeesShort(total)} authorised across ${jobs} ${plural(jobs, "job", "jobs")}.`;
}

export function repeatsSentence(rows: OpsDashboard["repeats"]): string {
  if (rows.length === 0) return "No part was replaced twice on one unit.";
  return `${rows.length} ${plural(rows.length, "part was", "parts were")} replaced more than once on one unit.`;
}

export function cancelSentence(data: OpsDashboard["cancellations_7d"]): string {
  if (data.count === 0) return "No cancellations in 7 days.";
  return `${data.count} cancelled, ${formatRupeesShort(data.released_paise)} released.`;
}

export function teamSentence(team: OpsDashboard["team_health"]): string {
  const never = team.never_signed_in === 0 ? "" : `, ${team.never_signed_in} never signed in`;
  return `${team.signed_in_7d} of ${team.active} active people signed in this week${never}.`;
}
