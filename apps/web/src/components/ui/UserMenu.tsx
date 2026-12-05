import { useEffect, useRef, useState } from "react";
import { useInRouterContext, useNavigate } from "react-router-dom";
import { copyFor, type Copy } from "../../core/copy";
import { Icon } from "./Icon";

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (
    (parts[0]?.[0] ?? "") + (parts.length > 1 ? (parts.at(-1)?.[0] ?? "") : "")
  ).toUpperCase();
}

// "Profile" opens the account page. It needs the router, so it is left out where there is none.
function ProfileItem({ label, close }: { label: string; close(): void }) {
  const navigate = useNavigate();
  return (
    <button
      type="button"
      role="menuitem"
      onClick={() => {
        close();
        navigate("/profile");
      }}
    >
      {label}
    </button>
  );
}

// The signed-in person: name and role, with Sign out inside a small menu. Escape and a click
// outside close it.
export function UserMenu({
  name,
  roleLabel,
  onSignOut,
  copy = copyFor("en"),
  languageLabel,
  onSettings,
}: {
  name: string;
  roleLabel: string;
  onSignOut(): void;
  copy?: Copy;
  languageLabel?: string;
  onSettings?(): void;
}) {
  const [open, setOpen] = useState(false);
  const inRouter = useInRouterContext();
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    popup.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    const onDown = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [open]);
  return (
    <div className="user-menu" ref={box}>
      <button
        type="button"
        ref={trigger}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${copy.profile}: ${name}, ${roleLabel}`}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="avatar" aria-hidden="true">
          {initials(name)}
        </span>
        <span className="user-name">{name}</span>
        <Icon name="down" size={16} />
      </button>
      {open && (
        <div
          className="menu-pop"
          role="menu"
          ref={popup}
          onKeyDown={(event) => {
            if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
            const items = Array.from(
              popup.current?.querySelectorAll<HTMLButtonElement>("button") ?? [],
            );
            if (!items.length) return;
            event.preventDefault();
            const current = items.indexOf(document.activeElement as HTMLButtonElement);
            const index =
              event.key === "Home"
                ? 0
                : event.key === "End"
                  ? items.length - 1
                  : (current + (event.key === "ArrowUp" ? -1 : 1) + items.length) % items.length;
            items[index]?.focus();
          }}
        >
          <div className="who">
            <strong>{name}</strong>
            <span className="role-badge">{roleLabel}</span>
          </div>
          {languageLabel && <p>{languageLabel}</p>}
          {inRouter && <ProfileItem label={copy.profile} close={() => setOpen(false)} />}
          {onSettings && (
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                trigger.current?.focus();
                setOpen(false);
                onSettings();
              }}
            >
              {copy.settings}
            </button>
          )}
          <button type="button" role="menuitem" onClick={onSignOut}>
            {copy.signOut}
          </button>
        </div>
      )}
    </div>
  );
}
