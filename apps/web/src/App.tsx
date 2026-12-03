import { useState, type FormEvent, type ReactNode } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { Manager } from "./screens/Manager";
import { Ops } from "./screens/Ops";
import { Tech } from "./screens/Tech";
import { ServicesFromToken, useServices } from "./services";

// Core has no login endpoint yet, so a developer pastes a token here. It stays in memory: a
// reload asks for it again. The demo login will come from Core.
function DevToken({ onToken }: { onToken(token: string): void }) {
  const [draft, setDraft] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    onToken(draft.trim());
  }
  return (
    <form className="token" onSubmit={submit}>
      <label>
        Dev token (kept in memory only)
        <input
          type="password"
          autoComplete="off"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
      </label>
      <button type="submit">Use token</button>
    </form>
  );
}

function NeedsToken({ children }: { children: ReactNode }) {
  return useServices() ? (
    children
  ) : (
    <main>
      <p>Paste a dev token above to load jobs.</p>
    </main>
  );
}

export function App() {
  const [token, setToken] = useState("");
  return (
    <ServicesFromToken token={token}>
      <header className="top">
        <h1>FieldSure</h1>
        <span className="chip">Synthetic demo data</span>
        <nav aria-label="Screens">
          <NavLink to="/tech">Technician</NavLink>
          <NavLink to="/manager">Manager</NavLink>
          <NavLink to="/ops">Ops</NavLink>
        </nav>
        <DevToken onToken={setToken} />
      </header>
      <Routes>
        <Route
          path="/tech"
          element={
            <NeedsToken>
              <Tech />
            </NeedsToken>
          }
        />
        <Route
          path="/manager"
          element={
            <NeedsToken>
              <Manager />
            </NeedsToken>
          }
        />
        <Route
          path="/ops"
          element={
            <NeedsToken>
              <Ops />
            </NeedsToken>
          }
        />
        <Route path="*" element={<Navigate to="/tech" replace />} />
      </Routes>
    </ServicesFromToken>
  );
}
