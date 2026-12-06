import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { copyFor } from "../../core/copy";
import { toDraftModel } from "../../core/draftModel";
import { context, draft } from "../../test/fakes";
import { SavedView } from "./SavedView";

describe("SavedView waiting for a part", () => {
  it("says the part is awaited, as a range, and gives no confirm-receipt action", () => {
    render(
      <SavedView
        draft={toDraftModel(draft({ phase: "COMMITTED" }))}
        context={context()}
        receipt={null}
        kinds={{}}
        copy={copyFor("en")}
        voiceActive={false}
        waiting={[{ name: "Pressure transducer", min: 2, max: 3 }]}
        onNext={vi.fn()}
        onStart={vi.fn()}
        onDetails={vi.fn()}
      />,
    );
    expect(screen.getByText(/Waiting for part/)).toBeTruthy();
    expect(screen.getByText(/about 2 to 3 days/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /received/i })).toBeNull();
  });
});
