"""Pydantic schemas for hospital bill auditing and reviewer decisions."""

from typing import Literal
from pydantic import BaseModel, Field

IssueCategory = Literal[
    "duplicate_charge",
    "unusual_price",
    "excess_quantity",
    "non_covered_item",
]

FindingSeverity = Literal["high", "medium", "low"]

ReviewerDecision = Literal["confirmed", "dismissed", "needs_review"]

RuleVerificationStatus = Literal["verified_reference", "illustrative_sample"]


class AuditLineItemInputSchema(BaseModel):
    """Reviewed line item submitted for auditing."""

    item_id: str = Field(..., min_length=1, max_length=64)
    service_name: str = Field(..., min_length=1, max_length=300)
    quantity: float | None = Field(default=None, ge=0)
    unit_price: float | None = Field(default=None, ge=0)
    total_amount: float | None = Field(default=None, ge=0)


class AuditBillHeaderInputSchema(BaseModel):
    """Reviewed bill metadata submitted for auditing."""

    hospital_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    total_amount: float | None = Field(default=None, ge=0)


class ReferencePriceRuleSchema(BaseModel):
    """Configurable reference pricing benchmark for a medicine or service."""

    rule_id: str
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    reference_unit_price: float = Field(..., gt=0)
    max_expected_multiplier: float = Field(default=1.5, ge=1.0)
    currency: str = "INR"
    verification_status: RuleVerificationStatus = "illustrative_sample"
    source_label: str = "Illustrative Sample Benchmark (INR, Unverified Market Price)"


class QuantityRuleSchema(BaseModel):
    """Configurable maximum expected quantity rule."""

    rule_id: str
    category: str
    keywords: list[str] = Field(default_factory=list)
    max_expected_quantity: float = Field(..., gt=0)
    verification_status: RuleVerificationStatus = "illustrative_sample"
    source_label: str = "Illustrative Sample Rule (Unverified)"


class CoverageRuleSchema(BaseModel):
    """Configurable insurance coverage exclusion screening rule."""

    rule_id: str
    category: str
    keywords: list[str] = Field(default_factory=list)
    reason: str
    severity: FindingSeverity = "medium"
    verification_status: RuleVerificationStatus = "illustrative_sample"
    source_label: str = "Illustrative Sample Coverage Exclusion (Unverified)"


class AuditRulesConfigSchema(BaseModel):
    """Full configurable ruleset returned by GET /api/audit/rules or passed as overrides."""

    rules_version: str = "1.1.0"
    default_currency: str = "INR"
    currency_symbol: str = "₹"
    default_rules_notice: str
    global_max_quantity: float = Field(default=30, gt=0)
    price_tolerance_multiplier: float = Field(default=1.5, ge=1.0)
    high_severity_price_multiplier: float = Field(default=2.5, ge=1.0)
    reference_prices: list[ReferencePriceRuleSchema] = Field(default_factory=list)
    quantity_rules: list[QuantityRuleSchema] = Field(default_factory=list)
    coverage_rules: list[CoverageRuleSchema] = Field(default_factory=list)


class AuditRuleOverridesSchema(BaseModel):
    """Optional partial rule overrides supplied at audit runtime."""

    global_max_quantity: float | None = Field(default=None, gt=0)
    reference_prices: list[ReferencePriceRuleSchema] | None = None
    quantity_rules: list[QuantityRuleSchema] | None = None
    coverage_rules: list[CoverageRuleSchema] | None = None


class AuditRunRequestSchema(BaseModel):
    """Request payload for POST /api/audit/run."""

    header: AuditBillHeaderInputSchema
    line_items: list[AuditLineItemInputSchema] = Field(..., min_length=1)
    rule_overrides: AuditRuleOverridesSchema | None = None


class AuditFindingSchema(BaseModel):
    """Single flagged anomaly for pre-payment review."""

    finding_id: str
    item_id: str
    row_numbers: list[int] = Field(default_factory=list)
    service_name: str
    issue_category: IssueCategory
    severity: FindingSeverity
    explanation: str
    original_amount: float
    potential_disputed_amount: float
    rule_id: str | None = None
    rule_verification_status: RuleVerificationStatus | Literal["deterministic_check"] = "deterministic_check"
    rule_source_label: str
    reviewer_status: ReviewerDecision = "needs_review"


class AuditSummaryMetricsSchema(BaseModel):
    """Aggregate summary metrics for an audit run."""

    total_line_items_audited: int
    flagged_item_count: int
    total_findings: int
    total_billed_amount: float
    potential_disputed_amount: float
    confirmed_disputed_amount: float
    confirmed_count: int
    dismissed_count: int
    needs_review_count: int
    category_counts: dict[str, int] = Field(default_factory=dict)
    severity_counts: dict[str, int] = Field(default_factory=dict)


class AuditRunResponseSchema(BaseModel):
    """Response payload for POST /api/audit/run."""

    audit_id: str | None = None
    currency: str = "INR"
    currency_symbol: str = "₹"
    audit_disclaimer: str
    uses_unverified_sample_rules: bool
    rules_version: str
    header: AuditBillHeaderInputSchema
    summary: AuditSummaryMetricsSchema
    findings: list[AuditFindingSchema] = Field(default_factory=list)


class FindingDecisionUpdateSchema(BaseModel):
    """Decision state for a single finding."""

    finding_id: str
    potential_disputed_amount: float = Field(ge=0)
    reviewer_status: ReviewerDecision


class ReviewSummaryRequestSchema(BaseModel):
    """Recalculate summary metrics after reviewer marks findings."""

    audit_id: str | None = None
    findings: list[FindingDecisionUpdateSchema] = Field(default_factory=list)


class ReviewSummaryResponseSchema(BaseModel):
    """Updated reviewer decision totals."""

    confirmed_count: int
    dismissed_count: int
    needs_review_count: int
    confirmed_disputed_amount: float
    active_disputed_amount: float
