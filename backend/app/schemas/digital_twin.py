"""Pydantic v2 schemas for Innovation 3: Patient Financial Digital Twin."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.insurance import NetworkStatus

_PSEUDONYM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,62}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LONG_DIGITS_RE = re.compile(r"^\d{10,}$")

_DISALLOWED_PII_KEYS = {
    "patient_name",
    "name",
    "full_name",
    "first_name",
    "last_name",
    "dob",
    "date_of_birth",
    "phone",
    "phone_number",
    "mobile",
    "email",
    "email_address",
    "aadhaar",
    "aadhar",
    "pan",
    "ssn",
    "address",
    "street_address",
    "policy_number",
    "raw_policy_number",
    "member_id",
    "insurance_card_number",
}

ScenarioType = Literal[
    "planned_procedure",
    "out_of_network_impact",
    "policy_tier_upgrade",
    "post_dispute_recovery",
    "custom_what_if",
]


def _scan_dict_for_pii_keys(payload: Any, path: str = "") -> None:
    if isinstance(payload, dict):
        for key, value in payload.items():
            key_lower = str(key).strip().lower()
            if key_lower in _DISALLOWED_PII_KEYS:
                loc = f"{path}.{key}" if path else key
                raise ValueError(f"Disallowed PII or raw policy-number field '{loc}' is not permitted.")
            _scan_dict_for_pii_keys(value, f"{path}.{key}" if path else str(key))
    elif isinstance(payload, list):
        for idx, item in enumerate(payload):
            _scan_dict_for_pii_keys(item, f"{path}[{idx}]")


class DigitalTwinCreateRequestSchema(BaseModel):
    """Request payload for POST /api/digital-twin/create."""

    model_config = ConfigDict(extra="forbid")

    patient_id: str | None = Field(
        default=None,
        max_length=64,
        description="Pseudonymous patient reference ID. Leave blank to auto-generate PTW-... pseudonym.",
    )
    profile_label: str | None = Field(default=None, max_length=120)
    currency: str = Field(default="INR", max_length=10)

    provider_name: str | None = Field(default=None, max_length=200)
    policy_type: str | None = Field(default=None, max_length=100)
    network_status: NetworkStatus = "unknown"
    policy_year_label: str | None = Field(default=None, max_length=40)
    policy_year_start: str | None = Field(default=None, max_length=20)
    policy_year_end: str | None = Field(default=None, max_length=20)

    annual_sum_insured: float | None = Field(default=None, ge=0)
    annual_deductible: float | None = Field(default=None, ge=0)
    copay_percentage: float | None = Field(default=None, ge=0, le=100)
    room_rent_limit_per_day: float | None = Field(default=None, ge=0)
    policy_conditions: dict[str, Any] = Field(default_factory=dict)

    authorization_confirmed: bool = False
    authorization_reference: str | None = Field(default=None, max_length=120)

    audit_ids: list[str] = Field(default_factory=list)
    evaluation_ids: list[str] = Field(default_factory=list)
    session_ids: list[str] = Field(default_factory=list)

    @field_validator("patient_id")
    @classmethod
    def _validate_pseudonym(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if "@" in cleaned or _LONG_DIGITS_RE.match(cleaned) or not _PSEUDONYM_RE.match(cleaned):
            raise ValueError(
                "patient_id must be an opaque pseudonymous identifier (3-63 chars: letters, digits, '-' or '_')."
            )
        return cleaned

    @field_validator("policy_year_start", "policy_year_end")
    @classmethod
    def _validate_iso_date(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not _DATE_RE.match(cleaned):
            raise ValueError("Policy-year dates must use YYYY-MM-DD format.")
        date.fromisoformat(cleaned)
        return cleaned

    @field_validator("policy_conditions")
    @classmethod
    def _validate_policy_conditions(cls, value: dict[str, Any]) -> dict[str, Any]:
        _scan_dict_for_pii_keys(value, "policy_conditions")
        return value

    @model_validator(mode="after")
    def _validate_policy_window_and_auth(self) -> "DigitalTwinCreateRequestSchema":
        if self.policy_year_start and self.policy_year_end:
            if date.fromisoformat(self.policy_year_start) > date.fromisoformat(self.policy_year_end):
                raise ValueError("policy_year_start cannot be later than policy_year_end.")
        has_links = bool(self.audit_ids or self.evaluation_ids or self.session_ids)
        if has_links and not self.authorization_confirmed:
            raise ValueError(
                "Explicit authorisation (authorization_confirmed=true) is required before linking billing, insurance, or Guardian records."
            )
        return self


class DigitalTwinSimulateRequestSchema(BaseModel):
    """Request payload for POST /api/digital-twin/simulate."""

    model_config = ConfigDict(extra="forbid")

    patient_id: str = Field(..., min_length=3, max_length=64)
    scenario_name: str = Field(..., min_length=2, max_length=120)
    scenario_type: ScenarioType = "custom_what_if"

    projected_bill_amount: float = Field(..., gt=0)
    projected_non_covered_amount: float = Field(default=0.0, ge=0)
    network_status_override: NetworkStatus | None = None
    out_of_network_penalty_pct: float = Field(default=0.0, ge=0, le=100)
    override_annual_sum_insured: float | None = Field(default=None, ge=0)
    override_annual_deductible: float | None = Field(default=None, ge=0)
    override_copay_percentage: float | None = Field(default=None, ge=0, le=100)
    assumed_dispute_recovery_amount: float = Field(default=0.0, ge=0)
    notes: str | None = Field(default=None, max_length=500)


class LinkedBillSummarySchema(BaseModel):
    """Sanitized summary of a linked AuditedBill (no patient PII)."""

    audit_id: str
    hospital_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    effective_date: str | None = None
    in_active_policy_year: bool | None = None
    policy_year_classification: str
    total_bill_amount: float
    potential_disputed_amount: float
    confirmed_disputed_amount: float
    audit_status: str


class LinkedEvaluationSummarySchema(BaseModel):
    """Sanitized summary of a linked InsuranceEvaluation (no raw policy number)."""

    evaluation_id: str
    linked_audit_id: str | None = None
    provider_name: str | None = None
    policy_type: str | None = None
    network_status: str
    coverage_status: str
    effective_date: str | None = None
    in_active_policy_year: bool | None = None
    policy_year_classification: str
    total_hospital_bill: float
    estimated_covered_amount: float
    estimated_non_covered_amount: float
    patient_payable_amount: float
    deductible_applied: float
    copay_applied: float
    sum_insured_shortfall: float


class LinkedGuardianSummarySchema(BaseModel):
    """Sanitized summary of a linked Pre-Bill Guardian session."""

    session_id: str
    bill_reference: str
    linked_audit_id: str | None = None
    linked_evaluation_id: str | None = None
    session_status: str
    human_approved: bool
    total_billed_amount: float
    confirmed_financial_amount: float
    potential_financial_impact: float
    unverified_amount: float
    verified_baseline_amount: float


class LinkingReportSchema(BaseModel):
    """Transparency report on newly attached links and duplicate-prevention actions."""

    newly_linked_audits: list[str] = Field(default_factory=list)
    newly_linked_evaluations: list[str] = Field(default_factory=list)
    newly_linked_sessions: list[str] = Field(default_factory=list)
    duplicate_links_skipped: list[str] = Field(default_factory=list)
    duplicate_bill_evaluations_skipped: list[str] = Field(default_factory=list)
    duplicate_bill_sessions_skipped: list[str] = Field(default_factory=list)


class ActualVerifiedFinancialsSchema(BaseModel):
    """Strictly separated verified actual historical financial totals from linked records."""

    data_source: Literal["actual_verified_records"] = "actual_verified_records"
    currency: str = "INR"
    linked_bills_count: int = 0
    active_policy_year_bills_count: int = 0
    outside_policy_year_bills_count: int = 0
    undated_bills_count: int = 0
    total_billed_all_linked: float = 0.0
    total_billed_active_policy_year: float = 0.0
    total_potential_disputed_amount: float = 0.0
    total_confirmed_disputed_amount: float = 0.0
    guardian_linked_sessions_count: int = 0
    guardian_confirmed_financial_amount: float = 0.0
    guardian_potential_financial_impact: float = 0.0
    guardian_unverified_amount: float = 0.0
    guardian_verified_baseline_amount: float = 0.0
    notes: list[str] = Field(default_factory=list)


class InsuranceEstimatesSummarySchema(BaseModel):
    """Strictly separated insurance coverage estimates and cumulative policy utilisation."""

    data_source: Literal["insurance_estimates"] = "insurance_estimates"
    is_estimate_only: Literal[True] = True
    guarantee_disclaimer: str
    currency: str = "INR"

    linked_evaluations_count: int = 0
    active_policy_year_evaluations_count: int = 0
    outside_policy_year_evaluations_count: int = 0
    undated_evaluations_count: int = 0

    policy_boundary_status: Literal[
        "bounded_policy_year",
        "unbounded_missing_policy_year",
    ]
    policy_complete: bool
    missing_policy_fields: list[str] = Field(default_factory=list)

    annual_sum_insured: float | None = None
    utilised_sum_insured: float | None = None
    remaining_sum_insured: float | None = None
    utilisation_percentage: float | None = None
    sum_insured_shortfall_in_year: float = 0.0

    annual_deductible: float | None = None
    deductible_absorbed_in_year: float = 0.0
    remaining_annual_deductible: float | None = None

    copay_percentage: float | None = None
    cumulative_estimated_covered_in_year: float = 0.0
    cumulative_estimated_non_covered_in_year: float = 0.0
    cumulative_copay_recorded_in_year: float = 0.0
    cumulative_estimated_patient_payable_in_year: float = 0.0
    cumulative_estimated_covered_all_linked: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class ScenarioCalculationSchema(BaseModel):
    """Persisted hypothetical What-If financial projection (never alters actual records)."""

    scenario_id: str
    patient_id: str
    scenario_name: str
    scenario_type: str
    data_source: Literal["hypothetical_simulation"] = "hypothetical_simulation"
    is_hypothetical: Literal[True] = True
    is_estimate_only: Literal[True] = True
    calculation_complete: bool
    missing_policy_fields_for_simulation: list[str] = Field(default_factory=list)

    projected_bill_amount: float
    effective_bill_after_dispute: float
    assumed_dispute_recovery_applied: float = 0.0
    network_status_used: str
    sum_insured_used: float | None = None
    deductible_limit_used: float | None = None
    copay_percentage_used: float | None = None

    starting_remaining_sum_insured: float | None = None
    starting_remaining_deductible: float | None = None

    projected_non_covered_exclusions: float | None = None
    projected_out_of_network_penalty: float | None = None
    projected_deductible_applied: float | None = None
    projected_copay_applied: float | None = None
    projected_shortfall: float | None = None
    projected_estimated_covered: float | None = None
    projected_patient_out_of_pocket: float | None = None
    post_scenario_remaining_balance: float | None = None

    delta_out_of_pocket_vs_actual_payable: float | None = None
    risk_level: Literal["low", "moderate", "high_shortfall_risk", "incomplete_policy_data"]
    notes: str | None = None
    disclaimers: list[str] = Field(default_factory=list)
    created_at: datetime


class DigitalTwinProfileResponseSchema(BaseModel):
    """Complete Patient Financial Digital Twin response for /create and GET /{patient_id}."""

    patient_id: str
    profile_label: str | None = None
    currency: str = "INR"
    provider_name: str | None = None
    policy_type: str | None = None
    network_status: str
    policy_year_label: str | None = None
    policy_year_start: str | None = None
    policy_year_end: str | None = None
    annual_sum_insured: float | None = None
    annual_deductible: float | None = None
    copay_percentage: float | None = None
    room_rent_limit_per_day: float | None = None
    policy_conditions: dict[str, Any] = Field(default_factory=dict)

    authorization_confirmed: bool
    authorization_reference: str | None = None
    authorized_at: datetime | None = None

    actual_verified_financials: ActualVerifiedFinancialsSchema
    insurance_estimates: InsuranceEstimatesSummarySchema
    linked_bills: list[LinkedBillSummarySchema] = Field(default_factory=list)
    linked_evaluations: list[LinkedEvaluationSummarySchema] = Field(default_factory=list)
    linked_guardian_sessions: list[LinkedGuardianSummarySchema] = Field(default_factory=list)
    linking_report: LinkingReportSchema | None = None

    disclaimers: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DigitalTwinScenariosResponseSchema(BaseModel):
    """Comparison view of actual baseline alongside persisted hypothetical scenarios."""

    patient_id: str
    currency: str = "INR"
    actual_verified_financials: ActualVerifiedFinancialsSchema
    insurance_estimates: InsuranceEstimatesSummarySchema
    hypothetical_projections: list[ScenarioCalculationSchema] = Field(default_factory=list)
    comparison_summary: dict[str, Any] = Field(default_factory=dict)
    disclaimers: list[str] = Field(default_factory=list)
