import { NavLink } from "react-router-dom";
import type { Copy } from "../../core/copy";
import { CountBadge } from "../ui/CountBadge";
import { Icon, type IconName } from "../ui/Icon";

export interface ManagerTab {
  to: string;
  label: string;
  icon: IconName;
  end?: boolean;
  badge?: boolean;
}

export function managerTabs(copy: Copy): ManagerTab[] {
  return [
    { to: "/manager", label: copy.mgrx.tabApprovals, icon: "check", end: true, badge: true },
    { to: "/manager/team", label: copy.mgrx.tabTeam, icon: "users" },
    { to: "/manager/history", label: copy.mgrx.tabHistory, icon: "clock" },
  ];
}

// The same three tabs as in the header, as a bar at the bottom of a phone. On a wide screen the
// header carries them and this bar is not shown.
export function ManagerTabBar({ copy }: { copy: Copy }) {
  return (
    <nav className="mgr-tabbar" aria-label={copy.mgrx.tabsLabel}>
      {managerTabs(copy).map((tab) => (
        <NavLink key={tab.to} to={tab.to} end={tab.end}>
          <span className="mgr-tab-icon">
            <Icon name={tab.icon} size={20} />
            {tab.badge && <CountBadge />}
          </span>
          {tab.label}
        </NavLink>
      ))}
    </nav>
  );
}
