"""API endpoints for Insurance Coverage Verification (Task 5 & Task 8 DB-backed)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.insurance import (
    InsuranceCheckRequestSchema,
    InsuranceCheckResponseSchema,
    InsurancePolicyInputSchema,
    InsuranceProvidersResponseSchema,
    InsuranceReviewRequestSchema,
    PolicyValidationResponseSchema,
)
from app.services.insurance_service import (
    apply_insurance_review_overrides,
    get_insurance_providers,
    run_insurance_coverage_check,
    validate_policy,
)

router = APIRouter(prefix="/insurance", tags=["Insurance"])


@router.get(
    "/providers",
    response_model=InsuranceProvidersResponseSchema,
    summary="List illustrative sample insurance providers and policy options",
)
async def list_insurance_providers() -> InsuranceProvidersResponseSchema:
    """Return illustrative sample insurance providers, policy types, and network status options."""
    return get_insurance_providers()


@router.post(
    "/policy",
    response_model=PolicyValidationResponseSchema,
    summary="Validate insurance policy details",
)
async def validate_insurance_policy(payload: InsurancePolicyInputSchema) -> PolicyValidationResponseSchema:
    """Validate and normalize entered policy details without logging sensitive contents."""
    return validate_policy(payload)


@router.post(
    "/check",
    response_model=InsuranceCheckResponseSchema,
    summary="Verify hospital bill against insurance policy details",
)
async def check_insurance_coverage(
    payload: InsuranceCheckRequestSchema,
    db: Session = Depends(get_db),
) -> InsuranceCheckResponseSchema:
    """Estimate line-item and policy-level insurance coverage in INR (₹) and persist non-sensitive summary."""
    return run_insurance_coverage_check(payload, db=db)


@router.post(
    "/review",
    response_model=InsuranceCheckResponseSchema,
    summary="Apply manual reviewer coverage overrides and recalculate",
)
async def review_insurance_coverage(
    payload: InsuranceReviewRequestSchema,
    db: Session = Depends(get_db),
) -> InsuranceCheckResponseSchema:
    """Update coverage decisions manually and recalculate estimated INR totals."""
    return apply_insurance_review_overrides(payload, db=db)
