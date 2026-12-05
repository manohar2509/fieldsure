import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { UserAccount } from "../core/auth";
import { CopyProvider } from "../copy";
import { getPrefs, resetPrefsCache } from "../core/prefs";
import { fakes, renderWith } from "../test/fakes";
import { Profile } from "./Profile";

const base: UserAccount = {
  id: "T-17",
  org_id: "ORG",
  email: "ravi@coolserv.demo",
  name: "Ravi",
  phone: null,
  role: "technician",
  status: "active",
  language: "hi-en",
  manager_id: "M-03",
  van_warehouse_id: "V-17",
  depot_warehouse_id: "DEPOT-MADHAPUR",
  default_tech_cap_paise: 300000,
  employee_code: "EMP-17",
  territory: "Madhapur",
  approval_limit_paise: null,
  region: null,
  notify_email: null,
  last_login_at: "2026-12-05T08:55:00Z",
};

const technician: UserAccount = {
  ...base,
  manager_name: "Priya",
  van_warehouse_name: "Van 17",
  depot_warehouse_name: "Madhapur depot",
};
const manager: UserAccount = {
  ...base,
  id: "M-03",
  name: "Priya",
  role: "manager",
  language: "en",
  manager_id: null,
  van_warehouse_id: null,
  depot_warehouse_id: null,
  default_tech_cap_paise: null,
  employee_code: null,
  territory: null,
  approval_limit_paise: 5000000,
  region: "Hyderabad",
  team: [
    { id: "T-17", name: "Ravi" },
    { id: "T-22", name: "Suresh" },
  ],
};
const ops: UserAccount = {
  ...base,
  id: "O-01",
  name: "Ops Desk",
  role: "ops",
  language: "en",
  manager_id: null,
  van_warehouse_id: null,
  depot_warehouse_id: null,
  default_tech_cap_paise: null,
  employee_code: null,
  territory: null,
};

function show(me: UserAccount, signIn: UserAccount = me) {
  const fake = fakes();
  fake.api.getMe = vi.fn().mockResolvedValue(me);
  fake.api.updatePreferences = vi.fn().mockResolvedValue({ ...me, phone: "+91 98765 43210" });
  const onUserUpdated = vi.fn();
  renderWith(fake, <Profile user={signIn} onUserUpdated={onUserUpdated} />);
  return { fake, onUserUpdated };
}

describe("Profile", () => {
  it("shows a technician's fields with names, not ids", async () => {
    show(technician, base);
    const list = (await screen.findByText("EMP-17")).closest("dl")!;
    expect(within(list).getByText("ravi@coolserv.demo")).toBeInTheDocument();
    await waitFor(() => expect(within(list).getByText("Priya")).toBeInTheDocument());
    expect(within(list).getByText("Van 17")).toBeInTheDocument();
    expect(within(list).getByText("Madhapur depot")).toBeInTheDocument();
    expect(within(list).getByText("Madhapur")).toBeInTheDocument();
    expect(within(list).getByText("₹3,000")).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
    expect(
      within(list).getByText("Approve a repair, see approvals or Operations."),
    ).toBeInTheDocument();
  });

  it("says 'Not set' for an empty field, never a blank", async () => {
    show({ ...technician, van_warehouse_name: null, van_warehouse_id: null });
    const list = (await screen.findByText("EMP-17")).closest("dl")!;
    const van = within(list).getByText("Van").closest("div")!;
    expect(van).toHaveTextContent("Not set");
    const phone = within(list).getByText("Phone").closest("div")!;
    expect(phone).toHaveTextContent("Not set");
  });

  it("shows a manager's region, limit and team", async () => {
    show(manager);
    expect(await screen.findByText("Hyderabad")).toBeInTheDocument();
    expect(screen.getByText("₹50,000")).toBeInTheDocument();
    expect(screen.getByText("Ravi, Suresh")).toBeInTheDocument();
    expect(screen.queryByText("Van")).not.toBeInTheDocument();
    expect(
      screen.getByText("Act as a technician, post jobs or open Operations."),
    ).toBeInTheDocument();
  });

  it("says when a manager has no limit and no team", async () => {
    show({ ...manager, approval_limit_paise: null, team: [] });
    expect(await screen.findByText("No limit set")).toBeInTheDocument();
    expect(screen.getByText("No technicians are mapped to you yet")).toBeInTheDocument();
  });

  it("shows Ops without technician or manager fields and states what Ops cannot do", async () => {
    show(ops);
    expect(await screen.findByText("Ops")).toBeInTheDocument();
    expect(screen.queryByText("Approval limit")).not.toBeInTheDocument();
    expect(screen.queryByText("Van")).not.toBeInTheDocument();
    expect(
      screen.getByText("Approve repairs, see a manager's decisions, act as a technician."),
    ).toBeInTheDocument();
  });

  it("changes only what was edited: the phone, then the language", async () => {
    const { fake, onUserUpdated } = show(manager);
    await screen.findByText("Hyderabad");
    const save = screen.getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Phone"), "+91 98765 43210");
    await userEvent.click(save);
    expect(fake.api.updatePreferences).toHaveBeenCalledWith({ phone: "+91 98765 43210" });
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(onUserUpdated).toHaveBeenCalledWith(expect.objectContaining({ id: "M-03" }));
    await userEvent.click(screen.getByRole("radio", { name: "తెలుగు" }));
    expect(screen.getByText(/Changing language stops voice/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(fake.api.updatePreferences).toHaveBeenLastCalledWith({ language: "te-en" });
  });

  it("offers no edit for anything else", async () => {
    show(technician);
    await screen.findByText("EMP-17");
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
    expect(screen.queryAllByRole("combobox")).toHaveLength(0);
    expect(screen.getAllByRole("radio", { name: /हिन्दी|తెలుగు|English/ })).toHaveLength(3);
  });

  it("shows the server's problem when saving fails", async () => {
    const { fake } = show(manager);
    fake.api.updatePreferences!.mockRejectedValue(new Error("Phone number is not valid"));
    await screen.findByText("Hyderabad");
    await userEvent.type(screen.getByLabelText("Phone"), "12");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Phone number is not valid");
  });

  it("falls back to the sign-in details with a retry when the account cannot be loaded", async () => {
    const fake = fakes();
    fake.api.getMe = vi.fn().mockRejectedValueOnce(new Error("down")).mockResolvedValue(technician);
    renderWith(fake, <Profile user={base} onUserUpdated={() => {}} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Some details could not be loaded");
    expect(screen.getByText("EMP-17")).toBeInTheDocument();
    expect(screen.queryByText("Van 17")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Van 17")).toBeInTheDocument();
  });
});

afterEach(() => {
  localStorage.clear();
  resetPrefsCache();
});

describe("Profile language and script", () => {
  const inLanguage = (me: UserAccount) => {
    const fake = fakes();
    fake.api.getMe = vi.fn().mockResolvedValue(me);
    fake.api.updatePreferences = vi.fn();
    renderWith(
      fake,
      <CopyProvider language={me.language} role={me.role}>
        <Profile user={me} onUserUpdated={() => {}} />
      </CopyProvider>,
    );
  };

  it("puts the language, the script and the phone first, and the read-only details in a fold", async () => {
    inLanguage(technician);
    const language = await screen.findByRole("radio", { name: "हिन्दी" });
    expect(language).toBeChecked();
    expect(screen.getByRole("radio", { name: "తెలుగు" })).not.toBeChecked();
    const fold = screen.getByText("मेरी जानकारी").closest("details")!;
    expect(fold).not.toHaveAttribute("open");
    expect(fold).toContainElement(screen.getByText("EMP-17"));
    expect(language.closest("details")).toBeNull();
  });

  it("is written in the person's own script, role and status included", async () => {
    inLanguage(technician);
    expect(await screen.findByText("टेक्नीशियन")).toBeInTheDocument();
    expect(screen.getByText("चालू")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "सेव करें" })).toBeDisabled();
    expect(screen.queryByText("Active")).toBeNull();
    expect(screen.getByText("रिपेयर मंज़ूर करना, मंज़ूरियाँ या ऑपरेशंस देखना।")).toBeInTheDocument();
    expect(document.querySelector("main")?.closest("[lang]")).toHaveAttribute("lang", "hi");
  });

  it("offers the script choice, applies it at once, and sends nothing to the server", async () => {
    const fake = fakes();
    fake.api.getMe = vi.fn().mockResolvedValue(technician);
    fake.api.updatePreferences = vi.fn();
    renderWith(
      fake,
      <CopyProvider language="hi-en" role="technician">
        <Profile user={technician} onUserUpdated={() => {}} />
      </CopyProvider>,
    );
    expect(await screen.findByRole("radio", { name: "हिन्दी", checked: true })).toBeInTheDocument();
    const roman = screen
      .getAllByRole("radio")
      .find((radio) => radio.getAttribute("value") === "roman")!;
    await userEvent.click(roman);
    expect(getPrefs().script).toBe("roman");
    expect(await screen.findByRole("button", { name: "Save karo" })).toBeInTheDocument();
    expect(screen.getByText("Technician")).toBeInTheDocument();
    expect(fake.api.updatePreferences).not.toHaveBeenCalled();
  });

  it("has no script choice for English, a manager or Ops", async () => {
    inLanguage({ ...technician, language: "en" });
    await screen.findByRole("radio", { name: "English", checked: true });
    expect(screen.queryByText("Write the screens in")).toBeNull();
  });

  it("keeps a manager on the Roman words until the manager screens have native ones", async () => {
    inLanguage({ ...manager, language: "hi-en" });
    expect(await screen.findByRole("button", { name: "Save karo" })).toBeInTheDocument();
    expect(screen.queryByText("सेव करें")).toBeNull();
    expect(screen.getByRole("radio", { name: "हिन्दी", checked: true })).toBeInTheDocument();
    expect(
      screen.queryAllByRole("radio").filter((r) => r.getAttribute("name") === "script"),
    ).toHaveLength(0);
  });
});
