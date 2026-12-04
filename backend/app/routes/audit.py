"""API endpoints for hospital bill auditing rules, audit execution, and reviewer summaries."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.audit import (
    AuditRulesConfigSchema,
    AuditRunRequestSchema,
    AuditRunResponseSchema,
    ReviewSummaryRequestSchema,
    ReviewSummaryResponseSchema,
)
from app.services.audit_service import (
    get_active_audit_rules,
    run_bill_audit,
    summarize_reviewer_decisions,
)

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get("/rules", response_model=AuditRulesConfigSchema, summary="Get configurable audit rules")
async def get_audit_rules() -> AuditRulesConfigSchema:
    """Return active configurable reference prices, quantity thresholds, and coverage rules."""
    return get_active_audit_rules()


@router.post("/run", response_model=AuditRunResponseSchema, summary="Run hospital bill audit")
async def execute_bill_audit(
    payload: AuditRunRequestSchema,
    db: Session = Depends(get_db),
) -> AuditRunResponseSchema:
    """Run duplicate, pricing, quantity, and coverage checks on reviewed bill data."""
    return run_bill_audit(payload, db=db)


@router.post(
    "/review-summary",
    response_model=ReviewSummaryResponseSchema,
    summary="Recalculate reviewer decision totals",
)
async def calculate_review_summary(
    payload: ReviewSummaryRequestSchema,
    db: Session = Depends(get_db),
) -> ReviewSummaryResponseSchema:
    """Recalculate confirmed, dismissed, and active disputed totals from reviewer decisions."""
    return summarize_reviewer_decisions(payload, db=db)
