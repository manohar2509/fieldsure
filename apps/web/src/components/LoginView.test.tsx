import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { loginDemo, loginWithGoogle, type AuthSession } from "../core/auth";
import { getPrefs, resetPrefsCache } from "../core/prefs";
import { LoginView } from "./LoginView";

vi.mock("../core/auth", () => ({ loginDemo: vi.fn(), loginWithGoogle: vi.fn() }));

const session = { access_token: "test" } as AuthSession;
let callbacks: Array<(response: { credential?: string }) => void>;
const config = { google_client_id: "client", demo_login_enabled: true };

beforeEach(() => {
  callbacks = [];
  window.google = {
    accounts: {
      id: {
        initialize: vi.fn((options) => callbacks.push(options.callback)),
        renderButton: vi.fn(),
      },
    },
  };
});
afterEach(() => {
  localStorage.clear();
  resetPrefsCache();
  vi.resetAllMocks();
  delete window.google;
  document.querySelector('script[src="https://accounts.google.com/gsi/client"]')?.remove();
});

function pending() {
  let resolve!: (value: AuthSession) => void;
  const promise = new Promise<AuthSession>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

function view() {
  const onSignedIn = vi.fn();
  return {
    ...render(<LoginView config={config} invitedEmail={null} onSignedIn={onSignedIn} />),
    onSignedIn,
  };
}

describe("LoginView attempts", () => {
  it("ignores a Google callback delivered after the screen unmounts", () => {
    const screen = view();
    screen.unmount();
    act(() => callbacks[0]!({ credential: "abandoned" }));
    expect(loginWithGoogle).not.toHaveBeenCalled();
    expect(screen.onSignedIn).not.toHaveBeenCalled();
  });

  it("does not sign in from a request that finishes after unmount", async () => {
    const request = pending();
    vi.mocked(loginWithGoogle).mockReturnValue(request.promise);
    const screen = view();
    act(() => callbacks[0]!({ credential: "credential" }));
    expect(loginWithGoogle).toHaveBeenCalledOnce();
    screen.unmount();
    await act(async () => request.resolve(session));
    expect(screen.onSignedIn).not.toHaveBeenCalled();
  });

  it("serializes duplicate Google callbacks and a simultaneous demo click", async () => {
    const request = pending();
    vi.mocked(loginWithGoogle).mockReturnValue(request.promise);
    const result = view();
    await userEvent.click(screen.getByText("Demo people"));
    await userEvent.click(screen.getByRole("radio", { name: /Ravi/ }));
    const ravi = screen.getByRole("button", { name: "Continue as Ravi" });
    act(() => {
      callbacks[0]!({ credential: "first" });
      callbacks[0]!({ credential: "second" });
      fireEvent.click(ravi);
    });
    expect(loginWithGoogle).toHaveBeenCalledTimes(1);
    expect(loginDemo).not.toHaveBeenCalled();
    await act(async () => request.resolve(session));
    expect(result.onSignedIn).toHaveBeenCalledExactlyOnceWith(session);
    act(() => callbacks[0]!({ credential: "after-success" }));
    expect(loginWithGoogle).toHaveBeenCalledTimes(1);
  });

  it("serializes demo and Google attempts, and ignores late demo success", async () => {
    const request = pending();
    vi.mocked(loginDemo).mockReturnValue(request.promise);
    const result = view();
    await userEvent.click(screen.getByText("Demo people"));
    await userEvent.click(screen.getByRole("radio", { name: /Ravi/ }));
    await userEvent.click(screen.getByRole("button", { name: "Continue as Ravi" }));
    act(() => callbacks[0]!({ credential: "second" }));
    expect(loginDemo).toHaveBeenCalledOnce();
    expect(loginWithGoogle).not.toHaveBeenCalled();
    result.unmount();
    await act(async () => request.resolve(session));
    expect(result.onSignedIn).not.toHaveBeenCalled();
  });

  it("invalidates a callback from a replaced Google client configuration", () => {
    const result = view();
    const previous = callbacks[0]!;
    result.rerender(
      <LoginView
        config={{ ...config, google_client_id: "replacement" }}
        invitedEmail={null}
        onSignedIn={result.onSignedIn}
      />,
    );
    act(() => previous({ credential: "old" }));
    expect(loginWithGoogle).not.toHaveBeenCalled();
  });

  it("removes a pending Google script load handler when unmounted", () => {
    delete window.google;
    const result = view();
    const script = document.querySelector('script[src="https://accounts.google.com/gsi/client"]')!;
    result.unmount();
    const initialize = vi.fn();
    window.google = { accounts: { id: { initialize, renderButton: vi.fn() } } };
    act(() => script.dispatchEvent(new Event("load")));
    expect(initialize).not.toHaveBeenCalled();
  });

  it("shows each demo person with a role, and keeps Continue off until one is chosen", async () => {
    const result = view();
    await userEvent.click(screen.getByText("Demo people"));
    expect(screen.getAllByRole("radio")).toHaveLength(4);
    expect(screen.getByRole("radio", { name: /Priya.*Manager/ })).toBeInTheDocument();
    const go = screen.getByRole("button", { name: "Choose a person to continue" });
    expect(go).toBeDisabled();
    await userEvent.click(screen.getByRole("radio", { name: /Priya/ }));
    await userEvent.click(screen.getByRole("button", { name: "Continue as Priya" }));
    expect(loginDemo).toHaveBeenCalledExactlyOnceWith("M-03");
    expect(result.onSignedIn).not.toHaveBeenCalledTimes(2);
  });

  it("still shows a disabled Google button, with the reason, when Google is not set up", () => {
    render(
      <LoginView
        config={{ google_client_id: null, demo_login_enabled: true }}
        invitedEmail={null}
        onSignedIn={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: "Sign in with Google" })).toBeDisabled();
    expect(screen.getByText(/Google sign-in is not set up/)).toBeInTheDocument();
  });

  it("lets a person who does not read English choose the language of the sign-in section", async () => {
    render(
      <LoginView
        config={{ google_client_id: null, demo_login_enabled: true }}
        invitedEmail={null}
        onSignedIn={vi.fn()}
      />,
    );
    const group = screen.getByRole("group", { name: "Language · भाषा · భాష" });
    expect(group).toHaveTextContent("हिन्दीతెలుగుEnglish");
    expect(screen.getByRole("heading", { name: "Sign in to FieldSure" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "हिन्दी" }));
    expect(screen.getByRole("heading", { name: "FieldSure में साइन इन करें" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Google से साइन इन करें" })).toBeDisabled();
    expect(screen.getByText("डेमो के लोग")).toBeInTheDocument();
    expect(getPrefs().loginLang).toBe("hi-en");
    await userEvent.click(screen.getByRole("button", { name: "తెలుగు" }));
    expect(screen.getByRole("heading", { name: "FieldSureలో సైన్ ఇన్ చేయండి" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "తెలుగు" })).toHaveAttribute("aria-pressed", "true");
    // The headline and the example card stay English.
    expect(screen.getByText("Voice agent for HVAC repair requests")).toBeInTheDocument();
  });
});
