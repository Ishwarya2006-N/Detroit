"""API endpoints for Audit Reports and PDF/CSV Export (Task 7 & Task 8 DB-backed)."""

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.history_reports import AuditHistoryListResponseSchema, AuditHistorySummarySchema
from app.services.report_service import (
    export_reports_csv,
    export_reports_pdf,
    get_reports_audits,
    get_reports_summary,
)

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get(
    "/summary",
    response_model=AuditHistorySummarySchema,
    summary="Get audit reports aggregate summary",
)
async def fetch_reports_summary(
    start_date: str | None = Query(default=None, description="Filter from date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Filter to date (YYYY-MM-DD)"),
    audit_status: str | None = Query(default=None, description="Filter by audit status"),
    db: Session = Depends(get_db),
) -> AuditHistorySummarySchema:
    """Return report summary metrics computed strictly from persisted audit records."""
    return get_reports_summary(
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )


@router.get(
    "/audits",
    response_model=AuditHistoryListResponseSchema,
    summary="Get audit records for reporting",
)
async def fetch_reports_audits(
    search: str | None = Query(default=None, description="Search by hospital name, bill number, or audit ID"),
    start_date: str | None = Query(default=None, description="Filter from date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Filter to date (YYYY-MM-DD)"),
    audit_status: str | None = Query(default=None, description="Filter by audit status"),
    db: Session = Depends(get_db),
) -> AuditHistoryListResponseSchema:
    """Return audit records matching optional report filters."""
    return get_reports_audits(
        search=search,
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )


@router.get(
    "/export/pdf",
    summary="Export audit summary report as PDF",
)
async def download_reports_pdf(
    start_date: str | None = Query(default=None, description="Filter from date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Filter to date (YYYY-MM-DD)"),
    audit_status: str | None = Query(default=None, description="Filter by audit status"),
    db: Session = Depends(get_db),
) -> Response:
    """Render and download an A4 PDF audit report with INR formatting and page numbers."""
    pdf_bytes = export_reports_pdf(
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="MediAudit_AI_Audit_Report.pdf"'},
    )


@router.get(
    "/export/csv",
    summary="Export audit records as CSV",
)
async def download_reports_csv(
    start_date: str | None = Query(default=None, description="Filter from date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Filter to date (YYYY-MM-DD)"),
    audit_status: str | None = Query(default=None, description="Filter by audit status"),
    db: Session = Depends(get_db),
) -> Response:
    """Export matching audit records as UTF-8 CSV."""
    csv_bytes = export_reports_csv(
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="MediAudit_AI_Audit_Report.csv"'},
    )
