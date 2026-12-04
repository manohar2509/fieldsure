import type { ReactNode } from "react";
import { Icon } from "../ui/Icon";

export function TechHeader({
  title,
  subtitle,
  status,
  statusOn,
  backLabel,
  onBack,
  menuLabel,
  onMenu,
}: {
  title: string;
  subtitle?: string;
  status?: string;
  statusOn?: boolean;
  backLabel?: string;
  onBack?(): void;
  menuLabel?: string;
  onMenu?(): void;
}): ReactNode {
  return (
    <header className="tech-header">
      {onBack && (
        <button type="button" className="icon" aria-label={backLabel} onClick={onBack}>
          <Icon name="back" />
        </button>
      )}
      <div className="tech-title">
        <h1>{title}</h1>
        {subtitle && <p className="sub">{subtitle}</p>}
        {status && (
          <p className="tech-status" role="status">
            <span className={`dot ${statusOn ? "on" : ""}`} aria-hidden="true" /> {status}
          </p>
        )}
      </div>
      {onMenu && (
        <button type="button" className="icon" aria-label={menuLabel} onClick={onMenu}>
          <Icon name="menu" />
        </button>
      )}
    </header>
  );
}
