import type { ReactNode } from "react";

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
  menuLabel: string;
  onMenu(): void;
}): ReactNode {
  return (
    <header className="tech-header">
      {onBack && (
        <button type="button" className="icon secondary" aria-label={backLabel} onClick={onBack}>
          <span aria-hidden="true">←</span>
        </button>
      )}
      <div className="tech-title">
        <h1>{title}</h1>
        {subtitle && <p className="muted">{subtitle}</p>}
        {status && (
          <p className="tech-status" role="status">
            <span aria-hidden="true">{statusOn ? "●" : "○"}</span> {status}
          </p>
        )}
      </div>
      <button type="button" className="icon secondary" aria-label={menuLabel} onClick={onMenu}>
        <span aria-hidden="true">☰</span>
      </button>
    </header>
  );
}
