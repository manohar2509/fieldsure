import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copyFor, LANGUAGES } from "../../core/copy";
import type { ErrorKind } from "../../voice/voiceState";
import { RecoveryCard, StoppedCard } from "./RecoveryCard";
import { VoiceNotices } from "./VoiceNotices";

const KINDS: ErrorKind[] = ["permission", "insecure", "no_mic", "mic_lost", "network", "server"];

describe.each(LANGUAGES)("failure copy in %s", (lang) => {
  const copy = copyFor(lang);

  it.each(KINDS)("explains %s: what happened, what is safe, what to do", (kind) => {
    render(<RecoveryCard kind={kind} copy={copy} />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent(copy.job.failTitle[kind]);
    expect(alert).toHaveTextContent(copy.micFix[kind]);
    expect(alert).toHaveTextContent(copy.job.workSafe);
  });

  it("explains that the tries ran out", () => {
    render(<RecoveryCard kind="gaveUp" copy={copy} />);
    expect(screen.getByRole("alert")).toHaveTextContent(copy.reconnectFailed);
  });

  it("explains a pause and an end of session", () => {
    const { rerender } = render(<StoppedCard control="pause" copy={copy} />);
    expect(screen.getByText(copy.job.pausedTitle)).toBeInTheDocument();
    expect(screen.getByText(copy.job.pausedBody)).toBeInTheDocument();
    rerender(<StoppedCard control="end" copy={copy} />);
    expect(screen.getByText(copy.job.endedTitle)).toBeInTheDocument();
    expect(screen.getByText(copy.ended)).toBeInTheDocument();
  });

  it("explains that a manager timeout leaves the approval pending and tells the tech what to do", () => {
    render(<StoppedCard control="pause" reason="waiting_timeout" copy={copy} />);
    expect(screen.getByRole("status")).toHaveTextContent(copy.job.managerTimeout);
  });

  it.each(["stale", "duplicate", "stock", "state"] as const)(
    "gives the server reason for a blocked %s case and says nothing was saved",
    (key) => {
      const codes = {
        stale: "STALE_VERSION",
        duplicate: "DUPLICATE_OPERATION",
        stock: "INSUFFICIENT_STOCK",
        state: "ILLEGAL_STATE",
      };
      render(<VoiceNotices refusal={{ code: codes[key], heard: "" }} copy={copy} />);
      const note = screen.getByRole("status");
      expect(note).toHaveTextContent(copy.job.blockedTitle);
      expect(note).toHaveTextContent(copy.blocked[key]);
      expect(note).toHaveTextContent(copy.job.blockedNext);
    },
  );

  it("marks the uncertain number and asks to check it", () => {
    render(<VoiceNotices refusal={{ code: "CLARIFY", heard: "gas 20 kilo" }} copy={copy} />);
    expect(screen.getByText("20").tagName).toBe("B");
    expect(screen.getByText(copy.job.checkNumber)).toBeInTheDocument();
  });

  it("shows nothing for a refusal that is not one of these", () => {
    const { container } = render(
      <VoiceNotices refusal={{ code: "OTHER", heard: "" }} copy={copy} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
