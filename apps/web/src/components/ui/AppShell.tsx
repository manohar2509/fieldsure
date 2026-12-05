import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { copyFor, type Copy } from "../../core/copy";
import { BrandMark } from "./BrandMark";
import { CountBadge } from "./CountBadge";
import { Icon } from "./Icon";
import { UserMenu } from "./UserMenu";

export interface ShellUser {
  name: string;
  roleLabel: string;
  languageLabel?: string;
}

export interface AppShellProps {
  /** Sets the layout: `phone` is a centred 34 rem column (technician), `wide` fills the page. */
  frame?: "phone" | "wide";
  /** Extra class on the outer element, for density (`density-comfortable`). */
  className?: string;
  copy?: Copy;
  /** The signed in person. The avatar menu with Sign out shows whenever this is set. */
  user?: ShellUser;
  onSignOut?(): void;
  /** Adds a settings item to the avatar menu. */
  onSettings?(): void;
  /** Tabs in the header centre (manager, Ops). Each is a route. */
  nav?: { to: string; label: string; end?: boolean; badge?: boolean }[];
  /** A back arrow with the screen title, for a technician on a job. */
  back?: { label: string; onClick(): void };
  title?: string;
  subtitle?: string;
  /** Small state next to the avatar: a dot, a count. Identity and navigation only, no actions. */
  trailing?: ReactNode;
  /** Used only when there is no `user`. */
  menu?: { label: string; onClick(): void };
  children: ReactNode;
}

// One header and one layout for the technician, manager and Ops screens. The role screen is the
// children; the header carries identity and navigation only.
export function AppShell({
  frame = "wide",
  className,
  copy = copyFor("en"),
  user,
  onSignOut,
  onSettings,
  nav,
  back,
  title,
  subtitle,
  trailing,
  menu,
  children,
}: AppShellProps) {
  return (
    <div className={["app-shell", `app-shell-${frame}`, className].filter(Boolean).join(" ")}>
      <header className={`app-header${back ? " has-back" : ""}`}>
        {back && (
          <button type="button" className="icon" aria-label={back.label} onClick={back.onClick}>
            <Icon name="back" />
          </button>
        )}
        <span className="brand-mark">
          <BrandMark size={26} />
          <span className="brand-word">FieldSure</span>
        </span>
        {title ? (
          <div className="app-title">
            <h1>{title}</h1>
            {subtitle && <p className="sub">{subtitle}</p>}
          </div>
        ) : nav ? (
          <nav aria-label="Screens" className="shell-nav">
            {nav.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end}>
                {item.label}
                {item.badge && <CountBadge />}
              </NavLink>
            ))}
          </nav>
        ) : null}
        <span className="shell-spacer" />
        {trailing}
        {user ? (
          <UserMenu
            copy={copy}
            name={user.name}
            roleLabel={user.roleLabel}
            languageLabel={user.languageLabel}
            onSettings={onSettings}
            onSignOut={() => onSignOut?.()}
          />
        ) : (
          menu && (
            <button type="button" className="icon" aria-label={menu.label} onClick={menu.onClick}>
              <Icon name="menu" />
            </button>
          )
        )}
      </header>
      {children}
    </div>
  );
}
