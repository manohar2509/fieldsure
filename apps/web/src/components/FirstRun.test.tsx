import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { copyFor } from "../core/copy";
import { getPrefs, resetPrefsCache } from "../core/prefs";
import { fakes, renderWith } from "../test/fakes";
import { Tech } from "../screens/Tech";
import { FirstRun } from "./FirstRun";

afterEach(() => {
  localStorage.clear();
  resetPrefsCache();
  Reflect.deleteProperty(navigator, "mediaDevices");
});

function mic(result: "allow" | "refuse") {
  const stop = vi.fn();
  const getUserMedia = vi.fn(async () => {
    if (result === "refuse") throw new DOMException("no", "NotAllowedError");
    return { getTracks: () => [{ stop }] };
  });
  Object.defineProperty(navigator, "mediaDevices", { value: { getUserMedia }, configurable: true });
  return { getUserMedia, stop };
}

const view = (over: Partial<Parameters<typeof FirstRun>[0]> = {}) => {
  const props = {
    name: "Ravi",
    copy: copyFor("en"),
    onLanguage: vi.fn(),
    onDone: vi.fn(),
    ...over,
  };
  render(<FirstRun {...props} />);
  return props;
};

describe("FirstRun", () => {
  it("waits for saving and keeps a failed language selection retryable", async () => {
    let reject!: (reason?: unknown) => void;
    const save = vi.fn(
      () =>
        new Promise<void>((_resolve, no) => {
          reject = no;
        }),
    );
    view({ onLanguage: save });
    await userEvent.click(screen.getByRole("button", { name: "తెలుగు" }));
    expect(screen.getByRole("status")).toHaveTextContent("Saving language");
    expect(screen.getByRole("button", { name: "English" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "TURN ON MIC" })).not.toBeInTheDocument();
    await act(async () => reject(new Error("network")));
    expect(screen.getByRole("alert")).toHaveTextContent("could not be saved");
    save.mockImplementationOnce(async () => undefined);
    await userEvent.click(screen.getByRole("button", { name: "తెలుగు" }));
    await userEvent.click(screen.getByRole("button", { name: "Own script" }));
    expect(screen.getByRole("button", { name: "TURN ON MIC" })).toBeInTheDocument();
  });

  it("offers the three languages in their own script and sets the one chosen", async () => {
    const props = view();
    expect(screen.getByText("Hello Ravi")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "हिन्दी" })).toHaveAttribute("lang", "hi");
    expect(screen.getByRole("button", { name: "తెలుగు" })).toHaveAttribute("lang", "te");
    await userEvent.click(screen.getByRole("button", { name: "తెలుగు" }));
    expect(props.onLanguage).toHaveBeenCalledWith("te-en");
    // Telugu and Hindi ask once more how the screens should be written. This is the device
    // setting, so nothing is sent to the server.
    expect(screen.getByRole("heading", { name: "Write the screens in" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Roman letters" }));
    expect(getPrefs().script).toBe("roman");
    expect(props.onLanguage).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "TURN ON MIC" })).toBeInTheDocument();
  });

  it("asks the language question in all three languages, and skips the script question for English", async () => {
    view();
    expect(
      screen.getByRole("heading", { name: "भाषा चुनें · భాష ఎంచుకోండి · Choose language" }),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    expect(screen.queryByRole("heading", { name: "Write the screens in" })).toBeNull();
    expect(screen.getByRole("button", { name: "TURN ON MIC" })).toBeInTheDocument();
  });

  it("asks for the microphone once, releases it, and moves on to the practice", async () => {
    const { getUserMedia, stop } = mic("allow");
    view();
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    await userEvent.click(screen.getByRole("button", { name: "TURN ON MIC" }));
    expect(getUserMedia).toHaveBeenCalledWith({ audio: true });
    expect(stop).toHaveBeenCalled();
    expect(await screen.findByText("Practice")).toBeInTheDocument();
  });

  it("shows the steps and a retry when the microphone is refused, then recovers", async () => {
    const refused = mic("refuse");
    view();
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    await userEvent.click(screen.getByRole("button", { name: "TURN ON MIC" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The microphone is blocked.");
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    mic("allow");
    await userEvent.click(screen.getByRole("button", { name: "TRY AGAIN" }));
    expect(await screen.findByText("Practice")).toBeInTheDocument();
    expect(refused.getUserMedia).toHaveBeenCalledTimes(1);
  });

  it("treats a browser with no microphone support as a refusal", async () => {
    view();
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    await userEvent.click(screen.getByRole("button", { name: "TURN ON MIC" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("practises the confirm words on this phone only, then finishes", async () => {
    mic("allow");
    const props = view();
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    await userEvent.click(screen.getByRole("button", { name: "TURN ON MIC" }));
    await screen.findByText("Practice");
    await userEvent.click(screen.getByRole("button", { name: "Tap here when you have said it" }));
    expect(screen.getByText("Valve")).toBeInTheDocument();
    expect(screen.getByText(/YES CONFIRM/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Tap here when you have said it" }));
    expect(screen.getByRole("status")).toHaveTextContent("Good. You are ready.");
    await userEvent.click(screen.getByRole("button", { name: "FINISH" }));
    expect(props.onDone).toHaveBeenCalledTimes(1);
  });

  it("lets the person skip the practice", async () => {
    mic("allow");
    const props = view();
    await userEvent.click(screen.getByRole("button", { name: "English" }));
    await userEvent.click(screen.getByRole("button", { name: "TURN ON MIC" }));
    await screen.findByText("Practice");
    await userEvent.click(screen.getByRole("button", { name: "Skip" }));
    expect(props.onDone).toHaveBeenCalled();
  });
});

describe("first run inside the technician screen", () => {
  const user = {
    id: "T-17",
    org_id: "ORG",
    email: null,
    name: "Ravi",
    phone: null,
    role: "technician" as const,
    status: "active" as const,
    language: "en",
    van_warehouse_id: null,
    depot_warehouse_id: null,
    default_tech_cap_paise: null,
    employee_code: null,
    territory: null,
    approval_limit_paise: null,
    region: null,
    notify_email: null,
  };

  it("shares a pending onboarding language save with Profile settings", async () => {
    const fake = fakes();
    let resolve!: (value: typeof user) => void;
    fake.api.updatePreferences = vi.fn(
      () =>
        new Promise<typeof user>((done) => {
          resolve = done;
        }),
    );
    renderWith(fake, <Tech user={user} />);
    await userEvent.click(screen.getByRole("button", { name: "తెలుగు" }));
    await userEvent.click(screen.getByRole("button", { name: /Profile: Ravi/ }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Language and device settings" }));
    for (const button of screen.getAllByRole("button", { name: "English" }))
      expect(button).toBeDisabled();
    for (const button of screen.getAllByRole("button", { name: "हिन्दी" }))
      expect(button).toBeDisabled();
    expect(fake.api.updatePreferences).toHaveBeenCalledTimes(1);
    await act(async () => resolve({ ...user, language: "te-en" }));
    await userEvent.keyboard("{Escape}");
    expect(await screen.findByRole("button", { name: "Own script" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Profile: Ravi/ })).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "Own script" }));
    expect(screen.getByRole("button", { name: "TURN ON MIC" })).toBeInTheDocument();
  });

  it("is shown once, saves the language through the profile, and then never again", async () => {
    mic("allow");
    const fake = fakes();
    const updated = { ...user, language: "hi-en" };
    fake.api.updatePreferences = vi.fn().mockResolvedValue(updated);
    const onUserUpdated = vi.fn();
    const first = renderWith(fake, <Tech user={user} onUserUpdated={onUserUpdated} />);
    await userEvent.click(await screen.findByRole("button", { name: "हिन्दी" }));
    expect(fake.api.updatePreferences).toHaveBeenCalledWith({ language: "hi-en" });
    expect(onUserUpdated).toHaveBeenCalledWith(updated);
    await userEvent.click(await screen.findByRole("button", { name: "Own script" }));
    await userEvent.click(screen.getByRole("button", { name: "TURN ON MIC" }));
    await userEvent.click(await screen.findByRole("button", { name: "Skip" }));
    expect(await screen.findByRole("heading", { name: "Today's jobs" })).toBeInTheDocument();
    first.unmount();

    renderWith(fakes(), <Tech user={user} />);
    expect(await screen.findByRole("heading", { name: "Today's jobs" })).toBeInTheDocument();
    expect(screen.queryByText("Choose your language")).not.toBeInTheDocument();
  });

  it("is not shown to someone with no jobs in a way that blocks the empty state", async () => {
    localStorage.setItem("fieldsure.firstRun.T-17", "1");
    renderWith(fakes({ jobs: [] }), <Tech user={user} />);
    expect(await screen.findByText("No job right now")).toBeInTheDocument();
  });
});
