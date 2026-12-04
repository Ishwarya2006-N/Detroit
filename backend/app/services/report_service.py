"""Audit Reports service built strictly on persisted database audit records (Task 7 & Task 8)."""

from sqlalchemy.orm import Session

from app.schemas.history_reports import AuditHistoryListResponseSchema, AuditHistorySummarySchema
from app.services.history_service import (
    get_audit_history_summary,
    list_audit_history,
)
from app.utils.report_export import render_audit_report_csv, render_audit_report_pdf


def get_reports_summary(
    start_date: str | None = None,
    end_date: str | None = None,
    audit_status: str | None = None,
    db: Session | None = None,
) -> AuditHistorySummarySchema:
    """Return aggregate report KPIs calculated strictly from persisted audit records."""
    return get_audit_history_summary(
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )


def get_reports_audits(
    search: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    audit_status: str | None = None,
    db: Session | None = None,
) -> AuditHistoryListResponseSchema:
    """Return itemized audit records for reporting views."""
    return list_audit_history(
        search=search,
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )


def export_reports_pdf(
    start_date: str | None = None,
    end_date: str | None = None,
    audit_status: str | None = None,
    db: Session | None = None,
) -> bytes:
    """Generate formatted PDF audit report bytes from database records."""
    summary = get_reports_summary(start_date=start_date, end_date=end_date, audit_status=audit_status, db=db)
    audits = get_reports_audits(start_date=start_date, end_date=end_date, audit_status=audit_status, db=db)
    return render_audit_report_pdf(
        summary=summary,
        records=audits.records,
        start_date=start_date,
        end_date=end_date,
    )


def export_reports_csv(
    start_date: str | None = None,
    end_date: str | None = None,
    audit_status: str | None = None,
    db: Session | None = None,
) -> bytes:
    """Generate CSV audit report bytes from database records."""
    audits = get_reports_audits(start_date=start_date, end_date=end_date, audit_status=audit_status, db=db)
    return render_audit_report_csv(audits.records)
