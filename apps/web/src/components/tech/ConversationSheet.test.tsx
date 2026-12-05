import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { copyFor } from "../../core/copy";
import type { TimelineItem } from "../../core/techTimeline";
import { ConversationSheet } from "./ConversationSheet";

const t = (h: number, m: number) => new Date(2026, 11, 5, h, m).getTime();
const now = t(12, 0);
const items: TimelineItem[] = [
  { kind: "message", id: "1", who: "user", text: "do valve badlo", at: t(10, 41) },
  { kind: "message", id: "2", who: "model", text: "One valve.", at: t(10, 41) },
  { kind: "message", id: "3", who: "model", text: "Needs your manager.", at: t(10, 41) },
  { kind: "event", id: "e1", key: "sent", at: t(10, 42) },
  { kind: "event", id: "e2", key: "no", at: t(10, 51) },
  { kind: "gap", id: "g1", at: t(10, 52) },
  { kind: "message", id: "4", who: "user", text: "use depot stock", at: t(10, 52) },
];

const show = (over: Partial<Parameters<typeof ConversationSheet>[0]> = {}) => {
  const onClose = vi.fn();
  render(
    <ConversationSheet items={items} copy={copyFor("en")} now={now} onClose={onClose} {...over} />,
  );
  return onClose;
};

describe("ConversationSheet", () => {
  it("opens as a dialog named Conversation, and closes with a labelled button", async () => {
    const onClose = show();
    const dialog = screen.getByRole("dialog", { name: "Conversation" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    await vi.waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it("puts only the words in the bubble, and who and when under it", () => {
    show();
    const bubble = screen.getByText("do valve badlo");
    expect(bubble).toHaveTextContent(/^do valve badlo$/);
    expect(screen.getByText("You · 10:41")).toBeInTheDocument();
    expect(screen.getAllByText("Vira · 10:41")).toHaveLength(2);
  });

  it("shows the steps and the pauses as time marks, and Today at the top", () => {
    show();
    expect(screen.getByText("Today")).toBeInTheDocument();
    expect(screen.getByText("10:42 · Sent to the manager")).toBeInTheDocument();
    expect(screen.getByText("10:51 · The manager said no")).toBeInTheDocument();
    expect(screen.getByText("10:52")).toHaveClass("talk-pill");
  });

  it("names the day when the first message is not from today", () => {
    show({ now: new Date(2026, 11, 7, 9).getTime() });
    expect(screen.queryByText("Today")).toBeNull();
    expect(screen.getByText("5 Dec")).toBeInTheDocument();
  });

  it("adds how fast the last answer came, to that answer only", () => {
    show({ latencyMs: 1400 });
    expect(screen.getAllByText(/Replied in 1.4 s/)).toHaveLength(1);
    expect(screen.getByText("Vira · 10:41 · Replied in 1.4 s")).toBeInTheDocument();
  });

  it("says plainly when nothing has been said, and how many messages it keeps", () => {
    show({ items: [] });
    expect(screen.getByText("Nothing said yet.")).toBeInTheDocument();
    expect(screen.getByText("Shows the last 20 messages.")).toBeInTheDocument();
  });

  it("is written in Devanagari for a Hindi screen", () => {
    show({ copy: copyFor("hi-en", "native") });
    expect(screen.getByRole("dialog", { name: "बातचीत" })).toBeInTheDocument();
    expect(screen.getByText("आज")).toBeInTheDocument();
    expect(screen.getByText("10:42 · मैनेजर को भेजा")).toBeInTheDocument();
  });
});
