import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copyFor, LANGUAGES } from "../../core/copy";
import { toDraftModel } from "../../core/draftModel";
import { lineStatuses, stockChoices } from "../../core/lineStatus";
import type { DraftView } from "../../core/api";
import { draft } from "../../test/fakes";
import { AttentionCard } from "./AttentionCard";
import { Basket } from "./Basket";
import { StageSteps, stepIndex } from "./StageSteps";

const copy = copyFor("en");

const twoLines = (findings: DraftView["findings"]) => {
  const view = draft({ findings });
  const first = view.lines[0]!;
  view.lines = [
    first,
    { ...first, part_id: "PT-01", name: "Pressure transducer", unit: "pc", qty: 1 },
  ];
  return toDraftModel(view);
};

const stockBlock = {
  rule: "R07" as const,
  severity: "block" as const,
  code: "INSUFFICIENT_STOCK" as const,
  message: "Choose an available source for RF-410A",
  options: ["RF-410A@PROCUREMENT", "RF-410A@V-17"],
};
const repeat = {
  rule: "R06" as const,
  severity: "warn" as const,
  code: "REPEAT_REPAIR" as const,
  message: "PT-01 was replaced on WO-4301, 19 days ago",
  options: [],
};

describe("line status from findings", () => {
  it("puts each finding on the line it names, the worst one winning", () => {
    const model = twoLines([stockBlock, repeat]);
    const status = lineStatuses(model);
    expect(status.get("RF-410A")).toEqual({ tone: "stop", reason: "stock" });
    expect(status.get("PT-01")).toEqual({ tone: "warn", reason: "repeat" });
  });

  it("leaves a line ready when the server said nothing about it, or only an info", () => {
    const info = {
      rule: "R04" as const,
      severity: "info" as const,
      code: null,
      message: "x",
      options: [],
    };
    const status = lineStatuses(twoLines([info]));
    expect([...status.values()].every((s) => s.tone === "ok")).toBe(true);
  });

  it("offers the sources the server listed for a blocked line", () => {
    const [choice] = stockChoices(twoLines([stockBlock]));
    expect(choice?.name).toBe("R410A refrigerant gas");
    expect(choice?.choices.map((c) => c.warehouseId)).toEqual(["PROCUREMENT", "V-17"]);
  });
});

describe("AttentionCard", () => {
  it.each(LANGUAGES)("explains a stock block and lists the sources (%s)", (lang) => {
    const c = copyFor(lang);
    render(<AttentionCard draft={twoLines([stockBlock])} kinds={{ "V-17": "van" }} copy={c} />);
    const card = screen.getByTestId("blocked-why");
    expect(card).toHaveTextContent(c.job.orderBlockedTitle);
    expect(card).toHaveTextContent(c.job.pickSource("R410A refrigerant gas"));
    expect(card).toHaveTextContent(c.fromProcurement);
    expect(card).toHaveTextContent(c.fromVan);
  });

  it("says the client limit in words when the block is about the whole order", () => {
    const cap = {
      rule: "R09" as const,
      severity: "block" as const,
      code: "CLIENT_CAP_EXCEEDED" as const,
      message: "x",
      options: [],
    };
    render(<AttentionCard draft={twoLines([cap])} kinds={{}} copy={copy} />);
    expect(screen.getByTestId("blocked-why")).toHaveTextContent(copy.reasonClientCap);
  });

  it("falls back to the manager note when nothing blocks", () => {
    render(<AttentionCard draft={twoLines([repeat])} kinds={{}} copy={copy} />);
    expect(screen.getByTestId("approval-why")).toBeInTheDocument();
    expect(screen.queryByTestId("blocked-why")).toBeNull();
  });
});

describe("StageSteps", () => {
  it("follows the stage and marks a step back in amber", () => {
    expect(
      ["ready", "basket", "waiting", "approved", "decide", "saved"].map((s) =>
        stepIndex(s as never),
      ),
    ).toEqual([0, 0, 1, 2, 2, 3]);
    const { container } = render(<StageSteps stage="waiting" copy={copy} />);
    expect(container.querySelector(".done")?.textContent).toBe("Order");
    expect(container.querySelector("[aria-current='step']")?.textContent).toBe("Manager");
    expect(container.querySelector(".back")).toBeNull();
    render(<StageSteps stage="basket" copy={copy} back />);
    expect(document.querySelector(".now.back")?.textContent).toBe("Order");
  });
});

describe("Basket change marks", () => {
  it("shows the old quantity struck next to the new one and the change strip", () => {
    const first = toDraftModel(draft({ version: 1 }));
    const view = draft({ version: 2 });
    view.lines = [{ ...view.lines[0]!, qty: 2000, amount_paise: 640000 }];
    view.total_paise = 640000;
    const { rerender } = render(<Basket draft={first} kinds={{}} copy={copy} />);
    rerender(<Basket draft={toDraftModel(view)} kinds={{}} copy={copy} />);
    expect(screen.getByTestId("change-strip")).toHaveTextContent("What changed in version 2");
    expect(document.querySelector(".order-qty s")?.textContent).toBe("3 kg");
    expect(document.querySelector(".order-qty .ud")?.textContent).toBe("2 kg");
    expect(document.querySelector(".order-total s")?.textContent).toBe("₹9,600");
  });

  it("marks a new line with a plus and underlines its name", () => {
    const first = toDraftModel(draft({ version: 1 }));
    const view = draft({ version: 2 });
    view.lines = [
      ...view.lines,
      { ...view.lines[0]!, part_id: "EV-01", name: "Expansion valve", unit: "pc", qty: 1 },
    ];
    const { rerender } = render(<Basket draft={first} kinds={{}} copy={copy} />);
    rerender(<Basket draft={toDraftModel(view)} kinds={{}} copy={copy} />);
    expect(document.querySelector(".mark-added")).not.toBeNull();
    expect(document.querySelector(".order-line.line-added strong.u")?.textContent).toBe(
      "Expansion valve",
    );
  });
});
