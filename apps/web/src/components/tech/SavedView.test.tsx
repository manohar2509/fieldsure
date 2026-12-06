import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { copyFor } from "../../core/copy";
import { toDraftModel } from "../../core/draftModel";
import { draft, receipt } from "../../test/fakes";
import { SavedView } from "./SavedView";

const model = toDraftModel(draft({ phase: "COMMITTED" }));

function show(language: "en" | "hi-en" | "te-en", status: "SYNCED" | "FAILED", outcome?: string) {
  const base = receipt();
  const view = {
    ...base,
    outcome: outcome ?? base.outcome,
    erp: { ...base.erp, status },
  } as typeof base;
  const copy = copyFor(language);
  render(
    <SavedView
      draft={model}
      context={null}
      receipt={view}
      kinds={{}}
      copy={copy}
      voiceActive={false}
      onNext={() => {}}
      onStart={() => {}}
      onDetails={() => {}}
    />,
  );
  return copy;
}

describe("SavedView office row", () => {
  it.each(["en", "hi-en", "te-en"] as const)(
    "says the office could not reserve the part when a refused authorisation failed (%s)",
    (language) => {
      const copy = show(language, "FAILED");
      expect(screen.getByText(copy.syncRefused)).toBeInTheDocument();
      expect(screen.queryByText(copy.syncOk)).not.toBeInTheDocument();
      expect(screen.queryByText(copy.syncLate)).not.toBeInTheDocument();
    },
  );

  it("keeps the late wording for a failed delivery that is not an authorisation", () => {
    const copy = show("en", "FAILED", "REPAIR_COMPLETED");
    expect(screen.getByText(copy.syncLate)).toBeInTheDocument();
    expect(screen.queryByText(copy.syncRefused)).not.toBeInTheDocument();
  });

  it("says the office is updated only when it is synced", () => {
    const copy = show("en", "SYNCED");
    expect(screen.getByText(copy.syncOk)).toBeInTheDocument();
    expect(screen.queryByText(copy.syncRefused)).not.toBeInTheDocument();
  });
});

describe("SavedView depot pick-up", () => {
  function showCollect(language: "en" | "hi-en" | "te-en", parts: string[], onCollect = vi.fn()) {
    const copy = copyFor(language);
    render(
      <SavedView
        draft={model}
        context={null}
        receipt={null}
        kinds={{}}
        copy={copy}
        voiceActive={false}
        collect={{ parts, busy: false, error: false, onCollect }}
        onNext={() => {}}
        onStart={() => {}}
        onDetails={() => {}}
      />,
    );
    return { copy, onCollect };
  }

  it.each(["en", "hi-en", "te-en"] as const)(
    "offers one Collected tap and says which part to collect (%s)",
    async (language) => {
      const { copy, onCollect } = showCollect(language, ["Pressure transducer"]);
      expect(screen.getByText(copy.collectLine("Pressure transducer"))).toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: copy.collectButton }));
      expect(onCollect).toHaveBeenCalledTimes(1);
    },
  );

  it("keeps the bottom bar to two actions while a pick-up is waiting", () => {
    const { copy } = showCollect("en", ["Pressure transducer"]);
    expect(screen.queryByRole("button", { name: copy.continueRepair })).not.toBeInTheDocument();
    expect(screen.getAllByRole("button").filter((b) => b.closest(".action-bar"))).toHaveLength(2);
  });

  it("offers to continue the repair when nothing is waiting at the depot", () => {
    const { copy } = showCollect("en", []);
    expect(screen.getByRole("button", { name: copy.continueRepair })).toBeInTheDocument();
  });

  it("shows no Collected button when nothing is waiting at the depot", () => {
    const { copy } = showCollect("en", []);
    expect(screen.queryByRole("button", { name: copy.collectButton })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.nextJob })).toBeInTheDocument();
  });
});
