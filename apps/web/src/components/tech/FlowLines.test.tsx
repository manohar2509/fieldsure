import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copyFor, LANGUAGES } from "../../core/copy";
import { toDraftModel } from "../../core/draftModel";
import { PHASES } from "../../core/vocab";
import { draft } from "../../test/fakes";
import { ApprovalNote } from "./ApprovalNote";
import { StatusLine } from "./StatusLine";

const warn = (code: "REPEAT_REPAIR" | "TECH_CAP_EXCEEDED" | "NOT_COVERED") => ({
  rule: "R06" as const,
  severity: "warn" as const,
  code,
  message: "x",
});

describe("ApprovalNote", () => {
  it.each(LANGUAGES)("says no approval is needed when the server found no reason (%s)", (lang) => {
    const copy = copyFor(lang);
    render(<ApprovalNote draft={toDraftModel(draft({ findings: [] }))} copy={copy} />);
    expect(screen.getByTestId("no-approval")).toHaveTextContent(copy.noApproval);
  });

  it.each(LANGUAGES)("names each reason when a manager is needed (%s)", (lang) => {
    const copy = copyFor(lang);
    const model = toDraftModel(
      draft({ findings: [warn("REPEAT_REPAIR"), warn("TECH_CAP_EXCEEDED"), warn("NOT_COVERED")] }),
    );
    render(<ApprovalNote draft={model} copy={copy} />);
    const box = screen.getByTestId("approval-why");
    expect(box).toHaveTextContent(copy.reasonRepeat);
    expect(box).toHaveTextContent(copy.reasonTechCap);
    expect(box).toHaveTextContent(copy.reasonCoverage);
    expect(screen.queryByTestId("no-approval")).toBeNull();
  });

  it("shows nothing for a blocked draft, which cannot go to a manager", () => {
    const blocked = {
      rule: "R07" as const,
      severity: "block" as const,
      code: "INSUFFICIENT_STOCK" as const,
      message: "x",
    };
    const { container } = render(
      <ApprovalNote draft={toDraftModel(draft({ findings: [blocked] }))} copy={copyFor("en")} />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});

describe("StatusLine", () => {
  it.each(LANGUAGES)("has a sentence for every phase with a version (%s)", (lang) => {
    const copy = copyFor(lang);
    for (const phase of PHASES) expect(copy.whereAmI[phase]).toBeTypeOf("function");
    render(
      <StatusLine
        draft={toDraftModel(draft({ phase: "AWAITING_APPROVAL", version: 4 }))}
        copy={copy}
      />,
    );
    expect(screen.getByTestId("where-am-i")).toHaveTextContent("4");
  });

  it("shows nothing before there is a draft", () => {
    const { container } = render(<StatusLine draft={null} copy={copyFor("en")} />);
    expect(container).toBeEmptyDOMElement();
  });
});

it("announces a current rejection instead of generic drafting", () => {
  const source = draft();
  source.approvals = [
    {
      version: source.version,
      canonical_hash: source.canonical_hash,
      decision: "rejected",
      superseded: false,
      manager_id: "M-03",
      decided_at: "2026-12-06T12:00:00Z",
    },
  ];
  render(<StatusLine draft={toDraftModel(source)} copy={copyFor("en")} />);
  expect(screen.getByTestId("where-am-i")).toHaveTextContent("The manager said no");
  expect(screen.getByTestId("where-am-i")).not.toHaveTextContent("Drafting");
});
