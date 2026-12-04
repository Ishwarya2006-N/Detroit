"""Pydantic schemas for Hospital Bill Dispute Letter Generation (Task 6)."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

DisputeStatus = Literal["Draft", "Approved"]
GenerationMode = Literal["structured_template"]


class DisputePatientDetailsSchema(BaseModel):
    """Optional explicitly provided patient details (never fabricated if absent)."""

    patient_name: str | None = Field(default=None, max_length=200)
    patient_id: str | None = Field(default=None, max_length=100)
    contact_info: str | None = Field(default=None, max_length=200)
    policy_number: str | None = Field(default=None, max_length=100)
    insurer_name: str | None = Field(default=None, max_length=200)


class DisputeBillHeaderSchema(BaseModel):
    """Hospital bill header metadata."""

    hospital_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    total_amount: float | None = Field(default=None, ge=0)


class DisputeFindingInputSchema(BaseModel):
    """Audit finding passed from Task 4 into dispute letter generation."""

    finding_id: str
    item_id: str
    row_numbers: list[int] = Field(default_factory=list)
    service_name: str
    issue_category: str
    severity: str
    explanation: str
    original_amount: float = Field(ge=0)
    potential_disputed_amount: float = Field(ge=0)
    rule_verification_status: str = "illustrative_sample"
    rule_source_label: str = ""
    reviewer_status: str = "needs_review"


class DisputeCoverageItemInputSchema(BaseModel):
    """Coverage breakdown row passed from Task 5 (optional)."""

    item_id: str
    service_name: str
    billed_amount: float = Field(ge=0)
    coverage_status: str
    eligible_amount: float = Field(ge=0)
    patient_payable: float = Field(ge=0)
    explanation: str


class DisputeInsuranceContextSchema(BaseModel):
    """Optional insurance verification summary & breakdown from Task 5."""

    coverage_status: str | None = None
    total_hospital_bill: float | None = Field(default=None, ge=0)
    estimated_covered_amount: float | None = Field(default=None, ge=0)
    estimated_non_covered_amount: float | None = Field(default=None, ge=0)
    patient_payable_amount: float | None = Field(default=None, ge=0)
    policy_complete: bool | None = None
    breakdown: list[DisputeCoverageItemInputSchema] = Field(default_factory=list)


class DisputeGenerateRequestSchema(BaseModel):
    """Request payload for POST /api/disputes/generate."""

    audit_id: str | None = None
    header: DisputeBillHeaderSchema
    patient: DisputePatientDetailsSchema | None = None
    findings: list[DisputeFindingInputSchema] = Field(default_factory=list)
    insurance: DisputeInsuranceContextSchema | None = None
    include_needs_review: bool = True


class DisputedItemDetailSchema(BaseModel):
    """Structured item-wise disputed entry included in the letter and PDF table."""

    item_id: str
    service_name: str
    issue_category: str
    severity: str
    verification_label: str
    reason: str
    original_amount: float = Field(ge=0)
    disputed_amount: float = Field(ge=0)
    reviewer_status: str


class DisputeLetterUpdateSchema(BaseModel):
    """Request payload for PUT /api/disputes/{dispute_id}."""

    recipient: str | None = Field(default=None, min_length=1, max_length=1000)
    subject: str | None = Field(default=None, min_length=1, max_length=400)
    letter_body: str | None = Field(default=None, min_length=1, max_length=25000)
    disputed_items: list[DisputedItemDetailSchema] | None = None


class DisputeApproveRequestSchema(BaseModel):
    """Optional metadata when approving a dispute draft."""

    approved_by: str | None = Field(default=None, max_length=200)
    reviewer_note: str | None = Field(default=None, max_length=1000)


class DisputeLetterRecordSchema(BaseModel):
    """Complete dispute letter record returned by API endpoints."""

    dispute_id: str
    status: DisputeStatus
    currency: str = "INR"
    currency_symbol: str = "₹"
    generation_mode: GenerationMode = "structured_template"
    generation_notice: str
    disclaimer: str
    letter_date: str
    recipient: str
    subject: str
    letter_body: str
    hospital_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    total_bill_amount: float = Field(ge=0)
    total_disputed_amount: float = Field(ge=0)
    disputed_items: list[DisputedItemDetailSchema] = Field(default_factory=list)
    insurance_notes: list[str] = Field(default_factory=list)
    missing_placeholders: list[str] = Field(default_factory=list)
    approved_by: str | None = None
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
