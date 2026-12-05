import type { CSSProperties } from "react";
import { NavLink } from "react-router-dom";
import { Icon, type IconName } from "../ui/Icon";

export interface OpsTab {
  to: string;
  label: string;
  icon: IconName;
  end?: boolean;
}

// The same five tabs in the header and, on a phone, in a bar at the bottom.
export const OPS_TABS: OpsTab[] = [
  { to: "/ops", label: "Overview", icon: "pulse", end: true },
  { to: "/ops/jobs", label: "Jobs", icon: "inbox" },
  { to: "/ops/people", label: "People", icon: "users" },
  { to: "/ops/insights", label: "Insights", icon: "chart" },
  { to: "/ops/activity", label: "Activity", icon: "clock" },
];

export function OpsTabBar() {
  return (
    <nav
      className="app-tabbar"
      aria-label="Ops screens"
      style={{ "--tabs": OPS_TABS.length } as CSSProperties}
    >
      {OPS_TABS.map((tab) => (
        <NavLink key={tab.to} to={tab.to} end={tab.end}>
          <span className="app-tab-icon">
            <Icon name={tab.icon} size={20} />
          </span>
          {tab.label}
        </NavLink>
      ))}
    </nav>
  );
}
