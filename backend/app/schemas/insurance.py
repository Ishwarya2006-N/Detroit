"""Pydantic schemas for Insurance Coverage Verification (Task 5)."""

from typing import Literal
from pydantic import BaseModel, Field

NetworkStatus = Literal["in_network", "out_of_network", "unknown"]

CoverageStatus = Literal[
    "Covered",
    "Partially Covered",
    "Not Covered",
    "Requires Manual Verification",
]

CheckResultStatus = Literal["pass", "warning", "fail", "manual_verification"]


class InsuranceProviderSchema(BaseModel):
    """Illustrative insurance provider metadata."""

    provider_id: str
    name: str
    is_sample_profile: bool = True
    note: str


class NetworkStatusOptionSchema(BaseModel):
    """Supported hospital network status option."""

    value: NetworkStatus
    label: str


class InsuranceProvidersResponseSchema(BaseModel):
    """Response payload for GET /api/insurance/providers."""

    currency: str = "INR"
    currency_symbol: str = "₹"
    policy_rules_notice: str
    providers: list[InsuranceProviderSchema] = Field(default_factory=list)
    policy_types: list[str] = Field(default_factory=list)
    network_statuses: list[NetworkStatusOptionSchema] = Field(default_factory=list)


class InsurancePolicyInputSchema(BaseModel):
    """Insurance policy form payload."""

    provider_name: str | None = Field(default=None, max_length=200)
    policy_number: str | None = Field(default=None, max_length=100)
    policy_type: str | None = Field(default=None, max_length=100)
    sum_insured: float | None = Field(default=None, ge=0)
    policy_start_date: str | None = None
    policy_expiry_date: str | None = None
    network_status: NetworkStatus = "unknown"
    copay_percentage: float | None = Field(default=0.0, ge=0, le=100)
    deductible_amount: float | None = Field(default=0.0, ge=0)
    pre_auth_confirmed: bool = False
    is_emergency: bool = False


class PolicyValidationResponseSchema(BaseModel):
    """Response payload for POST /api/insurance/policy."""

    currency: str = "INR"
    currency_symbol: str = "₹"
    is_complete: bool
    missing_fields: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)
    normalized_policy: InsurancePolicyInputSchema


class InsuranceBillLineItemSchema(BaseModel):
    """Line item from the reviewed hospital bill."""

    item_id: str = Field(..., min_length=1, max_length=64)
    service_name: str = Field(..., min_length=1, max_length=300)
    quantity: float | None = Field(default=None, ge=0)
    unit_price: float | None = Field(default=None, ge=0)
    total_amount: float | None = Field(default=None, ge=0)


class InsuranceBillHeaderSchema(BaseModel):
    """Hospital bill header metadata."""

    hospital_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    total_amount: float | None = Field(default=None, ge=0)


class InsuranceCheckRequestSchema(BaseModel):
    """Request payload for POST /api/insurance/check."""

    audit_id: str | None = None
    policy: InsurancePolicyInputSchema
    header: InsuranceBillHeaderSchema
    line_items: list[InsuranceBillLineItemSchema] = Field(..., min_length=1)


class PolicyVerificationCheckSchema(BaseModel):
    """Individual policy-level check outcome."""

    check_key: str
    title: str
    status: CheckResultStatus
    detail: str


class CoverageBreakdownItemSchema(BaseModel):
    """Per-item coverage estimation row."""

    item_id: str
    service_name: str
    billed_amount: float = Field(ge=0)
    coverage_status: CoverageStatus
    base_eligible_amount: float = Field(default=0.0, ge=0)
    eligible_amount: float = Field(ge=0)
    patient_payable: float = Field(ge=0)
    explanation: str
    pre_auth_required: bool = False
    reviewer_overridden: bool = False


class CoverageSummarySchema(BaseModel):
    """Aggregate estimated coverage summary in INR."""

    total_hospital_bill: float
    estimated_covered_amount: float
    estimated_non_covered_amount: float
    patient_payable_amount: float
    remaining_insurance_balance: float | None = None
    coverage_status: CoverageStatus
    deductible_applied: float
    copay_applied: float
    sum_insured_shortfall: float


class InsuranceCheckResponseSchema(BaseModel):
    """Response payload for POST /api/insurance/check and POST /api/insurance/review."""

    evaluation_id: str | None = None
    currency: str = "INR"
    currency_symbol: str = "₹"
    disclaimer: str
    uses_illustrative_rules: bool = True
    policy_complete: bool
    missing_policy_fields: list[str] = Field(default_factory=list)
    summary: CoverageSummarySchema
    checks: list[PolicyVerificationCheckSchema] = Field(default_factory=list)
    breakdown: list[CoverageBreakdownItemSchema] = Field(default_factory=list)


class CoverageDecisionOverrideSchema(BaseModel):
    """Reviewer manual override for a single line item's coverage decision."""

    item_id: str
    coverage_status: CoverageStatus
    eligible_amount: float | None = Field(default=None, ge=0)


class InsuranceReviewRequestSchema(BaseModel):
    """Request payload for POST /api/insurance/review."""

    audit_id: str | None = None
    policy: InsurancePolicyInputSchema
    header: InsuranceBillHeaderSchema
    breakdown: list[CoverageBreakdownItemSchema] = Field(..., min_length=1)
    overrides: list[CoverageDecisionOverrideSchema] = Field(default_factory=list)
