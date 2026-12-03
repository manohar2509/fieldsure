"""Worker service report wrappers (re-exports Core db report builder)."""

from services.core.db.repo.reports import build_service_report, render_pdf

__all__ = ["build_service_report", "render_pdf"]
