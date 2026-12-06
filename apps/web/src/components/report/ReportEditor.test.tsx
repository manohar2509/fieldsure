import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ApiError, type ServiceReport } from "../../core/api";
import { ALL_COPY, LANGUAGES } from "../../core/copy";
import { fakes, renderWith } from "../../test/fakes";
import { ReportEditor } from "./ReportEditor";

const base = (over: Partial<ServiceReport> = {}): ServiceReport => ({
  ok: true,
  work_order_id: "WO-4412",
  status: "authorised",
  summary: "s",
  gross_paise: 0,
  credit_paise: 0,
  net_paise: 0,
  client_name: "Aurora Mall",
  serial_no: "VRF-02",
  equipment_model: "VRF",
  symptom: null,
  site_name: null,
  site_address: null,
  scheduled_from: null,
  scheduled_to: null,
  notes: "",
  lines: [],
  signoff: null,
  photos: [],
  report_version: 0,
  photo_limits: { per_kind: 3, max_bytes: 5242880 },
  ...over,
});

function setup(report: ServiceReport, lang: "en" | "hi-en" | "te-en" = "en") {
  const fake = fakes();
  fake.api.getReport!.mockResolvedValue(report);
  renderWith(fake, <ReportEditor copy={ALL_COPY[lang]} workOrderId="WO-4412" tick={0} />);
  return fake;
}

describe("ReportEditor", () => {
  it("saves notes with the report version it read", async () => {
    const fake = setup(base({ report_version: 3, notes: "old" }));
    const box = await screen.findByLabelText("Work notes");
    await userEvent.clear(box);
    await userEvent.type(box, "Cleaned the coil");
    await userEvent.click(screen.getByRole("button", { name: "Save notes" }));
    await waitFor(() =>
      expect(fake.api.saveReportNotes).toHaveBeenCalledWith("WO-4412", 3, "Cleaned the coil"),
    );
    expect(await screen.findByText("Notes saved")).toBeInTheDocument();
  });

  it("does not offer to save notes that did not change", async () => {
    setup(base({ notes: "same" }));
    expect(await screen.findByRole("button", { name: "Save notes" })).toBeDisabled();
  });

  it("tells the technician when the report changed under them", async () => {
    const fake = setup(base());
    fake.api.saveReportNotes!.mockRejectedValue(new ApiError(409, "STALE_VERSION", "stale"));
    await userEvent.type(await screen.findByLabelText("Work notes"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Save notes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The report changed");
  });

  it("uploads a photo of the chosen kind and hides the button at the limit", async () => {
    const fake = setup(
      base({
        photos: [
          { id: "a", kind: "after", url: "https://signed/a" },
          { id: "b", kind: "after", url: "https://signed/b" },
          { id: "c", kind: "after", url: "https://signed/c" },
        ],
      }),
    );
    const input = (await screen.findByText("Add before photo")).querySelector("input")!;
    const file = new File([new Uint8Array([0xff, 0xd8, 0xff])], "a.jpg", { type: "image/jpeg" });
    await userEvent.upload(input, file);
    await waitFor(() =>
      expect(fake.api.addReportPhoto).toHaveBeenCalledWith("WO-4412", "before", file),
    );
    expect(screen.queryByText("Add after photo")).not.toBeInTheDocument();
    expect(screen.getAllByRole("img")).toHaveLength(3);
  });

  it("signs off by typed name with the version and the kind", async () => {
    const fake = setup(base({ report_version: 2 }));
    await userEvent.type(await screen.findByLabelText("Customer name"), "Asha Rao");
    await userEvent.click(screen.getByRole("button", { name: "Save sign-off" }));
    await waitFor(() =>
      expect(fake.api.signOffReport).toHaveBeenCalledWith("WO-4412", 2, {
        name: "Asha Rao",
        signature_kind: "typed",
        signature_data: "Asha Rao",
      }),
    );
  });

  it("will not sign without a name", async () => {
    setup(base());
    expect(await screen.findByRole("button", { name: "Save sign-off" })).toBeDisabled();
  });

  it("closes the form once signed", async () => {
    setup(
      base({
        signoff: { name: "Asha Rao", kind: "typed", data: "Asha Rao", at: "2026-12-06T10:00:00Z" },
      }),
    );
    expect(await screen.findByText(/Signed by Asha Rao/)).toBeInTheDocument();
    expect(screen.getByText(/report is closed/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save notes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save sign-off" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("Work notes")).toBeDisabled();
  });

  it("speaks Hinglish and Telugu-English", async () => {
    setup(base(), "hi-en");
    expect(await screen.findByText("Kaam ke notes")).toBeInTheDocument();
  });

  it("has the same report words in every language", () => {
    for (const lang of LANGUAGES)
      expect(Object.keys(ALL_COPY[lang].report)).toEqual(Object.keys(ALL_COPY.en.report));
  });
});
