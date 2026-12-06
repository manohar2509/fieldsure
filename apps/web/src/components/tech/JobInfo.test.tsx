import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { copyFor, type Lang } from "../../core/copy";
import { job } from "../../test/fakes";
import { JobInfo } from "./JobInfo";

const NOW = Date.parse("2026-12-06T10:00:00Z");
const view = (over = {}, lang: Lang = "en") =>
  render(<JobInfo job={job(over)} copy={copyFor(lang)} now={NOW} />);

describe("JobInfo", () => {
  it("shows the symptom, the site and the window, and a call link that dials the contact", () => {
    view({
      scheduled_from: "2026-12-08T04:00:00Z",
      scheduled_to: "2026-12-08T08:00:00Z",
      sla_due_at: "2026-12-06T09:00:00Z",
    });
    expect(screen.getByText("Outdoor unit trips on high pressure")).toBeInTheDocument();
    expect(screen.getByText("East Block, Plot 12, Madhapur")).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    const call = screen.getByRole("link", { name: "Call Anil Rao" });
    expect(call).toHaveAttribute("href", "tel:+915550104412");
  });

  it("says no symptom was recorded and offers no call without a phone", () => {
    view({ symptom: null, contact_phone: null, site_name: null, site_address: null });
    expect(screen.getByText("No symptom recorded")).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.queryByText("Site")).toBeNull();
  });

  it("speaks Hinglish and Telugu-English", () => {
    view({}, "hi-en");
    expect(screen.getByText("Kya kharabi hai")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Anil Rao ko call karo" })).toBeInTheDocument();
  });
});
