import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Api, CustomerReport as Report } from "../../core/api";
import { ALL_COPY } from "../../core/copy";
import { CustomerReport } from "../../screens/CustomerReport";
import { fakes, renderWith } from "../../test/fakes";
import { ReportBody } from "./ReportBody";
import { ReportLinks } from "./ReportLinks";

const doc: Report = {
  ok: true,
  work_order_id: "WO-4412",
  client_name: "Aurora Mall",
  serial_no: "VRF-02",
  equipment_model: "VRF",
  symptom: "No cooling",
  site_name: "East Block",
  site_address: null,
  scheduled_from: null,
  scheduled_to: null,
  notes: "Replaced the filter",
  lines: [{ name: "Filter", unit: "pcs", qty: 1, billable: true, amount_paise: 50000 }],
  net_paise: 50000,
  signoff: { name: "Asha Rao", kind: "typed", data: "Asha Rao", at: "2026-12-06T10:00:00Z" },
  photos: [{ id: "p1", kind: "before", url: "https://signed/p1" }],
  timeline: [
    {
      id: "t1",
      at: "2026-12-06T09:00:00Z",
      kind: "created",
      summary: "x",
      actor_role: null,
      actor_name: null,
      note: null,
      error: null,
      refs: [],
    },
  ],
  expires_at: "2026-12-09T00:00:00Z",
};

afterEach(() => vi.unstubAllGlobals());

function customerAt(route: string) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <Routes>
        <Route path="/r/:token" element={<CustomerReport />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ReportBody", () => {
  it("shows the document and the progress", () => {
    render(<ReportBody doc={doc} copy={ALL_COPY.en} timeline={doc.timeline} />);
    expect(screen.getByText("Replaced the filter")).toBeInTheDocument();
    expect(screen.getByText(/Signed by Asha Rao/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Before/ })).toHaveAttribute("src", "https://signed/p1");
    expect(screen.getByText("Job created")).toBeInTheDocument();
  });

  it("says so when there is no sign-off yet", () => {
    render(<ReportBody doc={{ ...doc, signoff: null }} copy={ALL_COPY.en} />);
    expect(screen.getByText("Not signed yet.")).toBeInTheDocument();
  });
});

describe("CustomerReport page", () => {
  it("reads the public route with no token header", async () => {
    const fetchFn = vi.fn().mockResolvedValue(new Response(JSON.stringify(doc), { status: 200 }));
    vi.stubGlobal("fetch", fetchFn);
    customerAt("/r/abc123");
    expect(await screen.findByText("Replaced the filter")).toBeInTheDocument();
    expect(fetchFn).toHaveBeenCalledWith("/v1/public/reports/abc123");
    expect(screen.getByRole("link", { name: "Open PDF" })).toHaveAttribute(
      "href",
      "/v1/public/reports/abc123/pdf",
    );
  });

  it("explains an ended link and an unknown one differently", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 410 })));
    const { unmount } = customerAt("/r/old");
    expect(await screen.findByRole("alert")).toHaveTextContent("link has ended");
    unmount();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 404 })));
    customerAt("/r/nope");
    expect(await screen.findByRole("alert")).toHaveTextContent("not valid");
  });

  it("uses the language in the address", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify(doc), { status: 200 })),
    );
    customerAt("/r/abc?lang=hi-en");
    expect(await screen.findByText("Aapki service report")).toBeInTheDocument();
  });
});

describe("ReportLinks", () => {
  it("makes a link, shows it once and lists active links to withdraw", async () => {
    const fake = fakes();
    fake.api.listReportLinks!.mockResolvedValue({
      ok: true,
      links: [
        {
          link_id: "L1",
          created_at: "2026-12-06T09:00:00Z",
          expires_at: "2026-12-09T09:00:00Z",
          revoked_at: null,
          active: true,
        },
        {
          link_id: "L0",
          created_at: "2026-12-01T09:00:00Z",
          expires_at: "2026-12-02T09:00:00Z",
          revoked_at: null,
          active: false,
        },
      ],
    });
    renderWith(
      fake,
      <ReportLinks
        copy={ALL_COPY.en}
        api={fake.api as unknown as Api}
        workOrderId="WO-4412"
        tick={0}
      />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Make a link" }));
    await waitFor(() => expect(fake.api.createReportLink).toHaveBeenCalledWith("WO-4412", 72));
    expect(await screen.findByText(/\/r\/tok123/)).toBeInTheDocument();
    const withdraw = await screen.findAllByRole("button", { name: "Withdraw" });
    expect(withdraw).toHaveLength(1);
    await userEvent.click(withdraw[0]!);
    await waitFor(() => expect(fake.api.revokeReportLink).toHaveBeenCalledWith("WO-4412", "L1"));
  });
});
