"""API endpoints for Audit History (Task 7 & Task 8 DB-backed)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.history_reports import (
    AuditHistoryDetailSchema,
    AuditHistoryListResponseSchema,
    AuditHistorySummarySchema,
)
from app.services.history_service import (
    get_audit_history_detail,
    get_audit_history_summary,
    list_audit_history,
)

router = APIRouter(prefix="/history", tags=["History"])


@router.get(
    "/summary",
    response_model=AuditHistorySummarySchema,
    summary="Get audit history aggregate summary",
)
async def fetch_history_summary(
    start_date: str | None = Query(default=None, description="Filter from date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Filter to date (YYYY-MM-DD)"),
    audit_status: str | None = Query(default=None, description="Filter by audit status"),
    db: Session = Depends(get_db),
) -> AuditHistorySummarySchema:
    """Return aggregate statistics over persisted audit history records."""
    return get_audit_history_summary(
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )


@router.get(
    "",
    response_model=AuditHistoryListResponseSchema,
    summary="List audit history records",
)
async def fetch_audit_history(
    search: str | None = Query(default=None, description="Search by hospital name, bill number, or audit ID"),
    start_date: str | None = Query(default=None, description="Filter from date (YYYY-MM-DD)"),
    end_date: str | None = Query(default=None, description="Filter to date (YYYY-MM-DD)"),
    audit_status: str | None = Query(default=None, description="Filter by audit status"),
    db: Session = Depends(get_db),
) -> AuditHistoryListResponseSchema:
    """List persisted audit history records with optional search and filters."""
    return list_audit_history(
        search=search,
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )


@router.get(
    "/{audit_id}",
    response_model=AuditHistoryDetailSchema,
    summary="Get detailed audit history record",
)
async def fetch_audit_history_detail(
    audit_id: str,
    db: Session = Depends(get_db),
) -> AuditHistoryDetailSchema:
    """Retrieve full metadata, findings, reviewer decisions, and dispute status for a specific audit ID."""
    return get_audit_history_detail(audit_id, db=db)
