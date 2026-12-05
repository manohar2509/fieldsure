import { useEffect, useRef } from "react";
import type { Copy } from "../../core/copy";
import { clockOf, isToday, type TimelineItem } from "../../core/techTimeline";
import { Sheet } from "../ui/Sheet";

const EVENT_WORD = {
  sent: "evSent",
  yes: "evYes",
  no: "evNo",
  saved: "evSaved",
} as const;

// What was said on this job and the steps between, with the time of each. Opens from the chat
// button in the state strip and covers the whole screen, so nothing slides under the button bar.
// A message holds only its words. Who said it and when sit on a small line under it.
export function ConversationSheet({
  items,
  copy,
  now,
  latencyMs,
  onClose,
}: {
  items: TimelineItem[];
  copy: Copy;
  now: number;
  latencyMs?: number | null;
  onClose(): void;
}) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [items.length]);
  const first = items[0];
  const lastReply = [...items]
    .reverse()
    .find((item) => item.kind === "message" && item.who === "model");
  return (
    <Sheet
      title={copy.conversation}
      closeLabel={copy.close}
      onClose={onClose}
      className="sheet-tall"
    >
      {items.length === 0 ? (
        <p className="muted">{copy.job.chatEmpty}</p>
      ) : (
        <div className="talk">
          {first && (
            <span className="talk-pill">
              {isToday(first.at, now)
                ? copy.job.chatToday
                : new Date(first.at).toLocaleDateString("en-GB", {
                    day: "numeric",
                    month: "short",
                  })}
            </span>
          )}
          {items.map((item, index) => {
            if (item.kind === "gap") {
              return (
                <span key={item.id} className="talk-pill">
                  {clockOf(item.at)}
                </span>
              );
            }
            if (item.kind === "event") {
              return (
                <span key={item.id} className={`talk-pill talk-event talk-${item.key}`}>
                  {clockOf(item.at)} · {copy.job[EVENT_WORD[item.key]]}
                </span>
              );
            }
            const before = items[index - 1];
            const newSpeaker = !(before && before.kind === "message" && before.who === item.who);
            const mine = item.who === "user";
            const reply = item === lastReply && latencyMs != null;
            return (
              <div
                key={item.id}
                className={`msg ${mine ? "msg-user" : "msg-agent"}${newSpeaker ? " first" : ""}`}
              >
                <p className="msg-text">{item.text}</p>
                <span className="msg-meta">
                  {mine ? copy.you : copy.agent} · {clockOf(item.at)}
                  {reply && ` · ${copy.replyTime((latencyMs / 1000).toFixed(1) + " s")}`}
                </span>
              </div>
            );
          })}
          <div ref={end} />
        </div>
      )}
      <p className="muted talk-foot">{copy.job.chatOlder}</p>
    </Sheet>
  );
}
