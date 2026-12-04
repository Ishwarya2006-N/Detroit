"""In-memory insurance coverage verification engine (Task 5).

Privacy guarantee: All policy and bill evaluations run strictly in memory and
never log or persist patient or policy details.
"""

import json
import re
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_session_factory, init_db
from app.models.audit import AuditedBill
from app.models.insurance import InsuranceEvaluation

from app.schemas.insurance import (
    CoverageBreakdownItemSchema,
    CoverageDecisionOverrideSchema,
    CoverageStatus,
    CoverageSummarySchema,
    InsuranceBillLineItemSchema,
    InsuranceCheckRequestSchema,
    InsuranceCheckResponseSchema,
    InsurancePolicyInputSchema,
    InsuranceProvidersResponseSchema,
    InsuranceProviderSchema,
    InsuranceReviewRequestSchema,
    NetworkStatusOptionSchema,
    PolicyValidationResponseSchema,
    PolicyVerificationCheckSchema,
)
from app.services.audit_service import format_inr, normalize_service_name

_INSURANCE_RULES_PATH = Path(__file__).resolve().parent.parent / "data" / "insurance_rules.json"

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%m/%d/%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
)


@lru_cache
def _load_insurance_rules() -> dict:
    """Load illustrative insurance policy rules from JSON."""
    with _INSURANCE_RULES_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _parse_date_flexible(raw: str | None) -> date | None:
    if not raw:
        return None
    cleaned = raw.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month) - (1 if end.day < start.day else 0)


def _resolve_billed_amount(item: InsuranceBillLineItemSchema) -> float:
    if item.total_amount is not None:
        return round(item.total_amount, 2)
    qty = item.quantity if item.quantity is not None and item.quantity > 0 else 1.0
    if item.unit_price is not None:
        return round(item.unit_price * qty, 2)
    return 0.0


def _match_keyword(normalized_name: str, keywords: list[str]) -> bool:
    for kw in keywords:
        norm_kw = normalize_service_name(kw)
        if norm_kw and re.search(rf"\b{re.escape(norm_kw)}\b", normalized_name):
            return True
    return False


def get_insurance_providers() -> InsuranceProvidersResponseSchema:
    """Return illustrative sample Indian insurance providers and policy metadata."""
    rules = _load_insurance_rules()
    return InsuranceProvidersResponseSchema(
        currency="INR",
        currency_symbol="₹",
        policy_rules_notice=rules.get("policy_rules_notice", ""),
        providers=[InsuranceProviderSchema(**p) for p in rules.get("providers", [])],
        policy_types=rules.get("policy_types", []),
        network_statuses=[NetworkStatusOptionSchema(**n) for n in rules.get("network_statuses", [])],
    )


def validate_policy(policy: InsurancePolicyInputSchema) -> PolicyValidationResponseSchema:
    """Validate insurance policy fields and report missing or inconsistent details."""
    missing: list[str] = []
    warnings: list[str] = []

    provider = (policy.provider_name or "").strip() or None
    policy_no = (policy.policy_number or "").strip() or None
    policy_type = (policy.policy_type or "").strip() or None

    if not provider:
        missing.append("provider_name")
    if not policy_no:
        missing.append("policy_number")
    if not policy_type or policy_type.lower() == "not specified":
        missing.append("policy_type")
    if policy.sum_insured is None:
        missing.append("sum_insured")

    start_dt = _parse_date_flexible(policy.policy_start_date)
    expiry_dt = _parse_date_flexible(policy.policy_expiry_date)

    if not policy.policy_start_date or start_dt is None:
        missing.append("policy_start_date")
        if policy.policy_start_date:
            warnings.append("Policy start date format could not be parsed (use YYYY-MM-DD).")
    if not policy.policy_expiry_date or expiry_dt is None:
        missing.append("policy_expiry_date")
        if policy.policy_expiry_date:
            warnings.append("Policy expiry date format could not be parsed (use YYYY-MM-DD).")

    if start_dt and expiry_dt and expiry_dt < start_dt:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Policy expiry date cannot be earlier than policy start date.",
        )

    if policy.network_status == "unknown":
        missing.append("network_status")
        warnings.append("Hospital network status is unknown; cashless vs. reimbursement rules cannot be confirmed.")

    if policy.sum_insured is not None and policy.sum_insured == 0:
        warnings.append("Sum insured is ₹0.00; no remaining coverage balance is available.")

    normalized = InsurancePolicyInputSchema(
        provider_name=provider,
        policy_number=policy_no,
        policy_type=policy_type,
        sum_insured=policy.sum_insured,
        policy_start_date=start_dt.isoformat() if start_dt else policy.policy_start_date,
        policy_expiry_date=expiry_dt.isoformat() if expiry_dt else policy.policy_expiry_date,
        network_status=policy.network_status,
        copay_percentage=policy.copay_percentage if policy.copay_percentage is not None else 0.0,
        deductible_amount=policy.deductible_amount if policy.deductible_amount is not None else 0.0,
        pre_auth_confirmed=policy.pre_auth_confirmed,
        is_emergency=policy.is_emergency,
    )

    return PolicyValidationResponseSchema(
        currency="INR",
        currency_symbol="₹",
        is_complete=len(missing) == 0,
        missing_fields=missing,
        validation_warnings=warnings,
        normalized_policy=normalized,
    )


def _evaluate_policy_level_checks(
    policy: InsurancePolicyInputSchema,
    validation: PolicyValidationResponseSchema,
    bill_date_raw: str | None,
    rules: dict,
    any_pre_auth_item: bool,
) -> tuple[list[PolicyVerificationCheckSchema], bool, bool, date | None, date]:
    """Evaluate active dates, waiting period, network, and pre-auth checks."""
    checks: list[PolicyVerificationCheckSchema] = []
    start_dt = _parse_date_flexible(policy.policy_start_date)
    expiry_dt = _parse_date_flexible(policy.policy_expiry_date)
    bill_dt = _parse_date_flexible(bill_date_raw) or date.today()

    policy_inactive = False
    initial_waiting_active = False

    # 1. Policy Period Check
    if start_dt and expiry_dt:
        if bill_dt < start_dt or bill_dt > expiry_dt:
            policy_inactive = True
            checks.append(
                PolicyVerificationCheckSchema(
                    check_key="policy_period",
                    title="Policy Validity Period",
                    status="fail",
                    detail=(
                        f"Bill date ({bill_dt.isoformat()}) falls outside the entered policy period "
                        f"({start_dt.isoformat()} to {expiry_dt.isoformat()})."
                    ),
                )
            )
        else:
            checks.append(
                PolicyVerificationCheckSchema(
                    check_key="policy_period",
                    title="Policy Validity Period",
                    status="pass",
                    detail=f"Bill date ({bill_dt.isoformat()}) is within the entered policy period.",
                )
            )
    else:
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="policy_period",
                title="Policy Validity Period",
                status="manual_verification",
                detail="Policy start and/or expiry date is missing; active coverage dates require manual verification.",
            )
        )

    # 2. Initial Waiting Period Check
    initial_wait_days = int(rules.get("initial_waiting_period_days", 30))
    if start_dt:
        days_since_start = (bill_dt - start_dt).days
        if days_since_start < 0:
            checks.append(
                PolicyVerificationCheckSchema(
                    check_key="waiting_period",
                    title="Waiting Period Check (Illustrative)",
                    status="fail",
                    detail="Bill date precedes the policy start date.",
                )
            )
        elif days_since_start < initial_wait_days and not policy.is_emergency:
            initial_waiting_active = True
            checks.append(
                PolicyVerificationCheckSchema(
                    check_key="waiting_period",
                    title="Waiting Period Check (Illustrative)",
                    status="warning",
                    detail=(
                        f"Only {days_since_start} day(s) elapsed since policy start ({start_dt.isoformat()}). "
                        f"Illustrative {initial_wait_days}-day initial waiting period may apply for non-emergency admissions."
                    ),
                )
            )
        else:
            checks.append(
                PolicyVerificationCheckSchema(
                    check_key="waiting_period",
                    title="Waiting Period Check (Illustrative)",
                    status="pass",
                    detail=(
                        "Emergency admission marked (initial waiting period typically waived)"
                        if policy.is_emergency
                        else f"{days_since_start} day(s) elapsed since policy start (exceeds illustrative {initial_wait_days}-day initial waiting period)."
                    ),
                )
            )
    else:
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="waiting_period",
                title="Waiting Period Check (Illustrative)",
                status="manual_verification",
                detail="Policy start date is missing; waiting period eligibility requires manual verification.",
            )
        )

    # 3. Network Hospital Eligibility
    if policy.network_status == "in_network":
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="network_eligibility",
                title="Network Hospital Eligibility",
                status="pass",
                detail="Marked In-Network: cashless processing may be available subject to insurer/TPA approval.",
            )
        )
    elif policy.network_status == "out_of_network":
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="network_eligibility",
                title="Network Hospital Eligibility",
                status="warning",
                detail="Marked Out-of-Network: reimbursement claim rules, sub-limits, or additional co-pay may apply.",
            )
        )
    else:
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="network_eligibility",
                title="Network Hospital Eligibility",
                status="manual_verification",
                detail="Hospital network status is unknown; verify cashless or reimbursement eligibility with the insurer.",
            )
        )

    # 4. Pre-Authorization Check
    if any_pre_auth_item:
        if policy.pre_auth_confirmed:
            checks.append(
                PolicyVerificationCheckSchema(
                    check_key="pre_authorization",
                    title="Pre-Authorization Requirement",
                    status="pass",
                    detail="High-value or specialized services detected; pre-authorization is marked as confirmed.",
                )
            )
        else:
            checks.append(
                PolicyVerificationCheckSchema(
                    check_key="pre_authorization",
                    title="Pre-Authorization Requirement",
                    status="manual_verification",
                    detail="One or more specialized/high-value items typically require pre-authorization approval before settlement.",
                )
            )
    else:
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="pre_authorization",
                title="Pre-Authorization Requirement",
                status="pass",
                detail="No specialized/high-value items crossed the illustrative pre-authorization trigger threshold.",
            )
        )

    if not validation.is_complete:
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="policy_completeness",
                title="Policy Information Completeness",
                status="manual_verification",
                detail=(
                    f"Missing policy details ({', '.join(f.replace('_', ' ') for f in validation.missing_fields)}). "
                    "Results require manual verification."
                ),
            )
        )

    return checks, policy_inactive, initial_waiting_active, start_dt, bill_dt


def _allocate_financials(
    raw_rows: list[dict],
    policy: InsurancePolicyInputSchema,
    policy_complete: bool,
    policy_inactive: bool,
    checks: list[PolicyVerificationCheckSchema],
) -> tuple[CoverageSummarySchema, list[CoverageBreakdownItemSchema]]:
    """Apply deductible, co-pay, and sum insured limits proportionally across eligible rows."""
    total_hospital_bill = round(sum(r["billed_amount"] for r in raw_rows), 2)
    raw_eligible_sum = round(sum(r["base_eligible"] for r in raw_rows), 2)
    estimated_non_covered = round(max(0.0, total_hospital_bill - raw_eligible_sum), 2)

    has_financial_terms = (
        policy.sum_insured is not None
        and not policy_inactive
        and bool(policy.provider_name)
        and bool(policy.policy_number)
        and bool(policy.policy_start_date)
        and bool(policy.policy_expiry_date)
    )

    if not has_financial_terms:
        breakdown: list[CoverageBreakdownItemSchema] = []
        for r in raw_rows:
            status_val: CoverageStatus = "Not Covered" if policy_inactive or r["status"] == "Not Covered" else "Requires Manual Verification"
            breakdown.append(
                CoverageBreakdownItemSchema(
                    item_id=r["item_id"],
                    service_name=r["service_name"],
                    billed_amount=r["billed_amount"],
                    coverage_status=status_val,
                    base_eligible_amount=0.0 if policy_inactive or r["status"] == "Not Covered" else r["base_eligible"],
                    eligible_amount=0.0,
                    patient_payable=r["billed_amount"],
                    explanation=r["explanation"],
                    pre_auth_required=r["pre_auth_required"],
                    reviewer_overridden=r["reviewer_overridden"],
                )
            )

        if policy.sum_insured is None:
            checks.append(
                PolicyVerificationCheckSchema(
                    check_key="sum_insured",
                    title="Available Sum Insured",
                    status="manual_verification",
                    detail="Sum Insured (₹) is missing; available coverage balance cannot be estimated.",
                )
            )

        summary = CoverageSummarySchema(
            total_hospital_bill=total_hospital_bill,
            estimated_covered_amount=0.0,
            estimated_non_covered_amount=total_hospital_bill,
            patient_payable_amount=0.0,
            remaining_insurance_balance=policy.sum_insured,
            coverage_status="Not Covered" if policy_inactive else "Requires Manual Verification",
            deductible_applied=0.0,
            copay_applied=0.0,
            sum_insured_shortfall=0.0,
        )
        return summary, breakdown

    deductible = float(policy.deductible_amount or 0.0)
    copay_pct = float(policy.copay_percentage or 0.0)
    sum_insured = float(policy.sum_insured or 0.0)

    deductible_applied = round(min(raw_eligible_sum, deductible), 2)
    after_deductible = round(max(0.0, raw_eligible_sum - deductible_applied), 2)
    copay_applied = round(after_deductible * (copay_pct / 100.0), 2)
    after_copay = round(max(0.0, after_deductible - copay_applied), 2)
    sum_insured_shortfall = round(max(0.0, after_copay - sum_insured), 2)
    estimated_covered = round(min(after_copay, sum_insured), 2)
    remaining_balance = round(max(0.0, sum_insured - estimated_covered), 2)
    # Patient cost-sharing on eligible items (deductible + co-pay + sum-insured cap shortfall)
    # Ensures: total_hospital_bill == estimated_covered + estimated_non_covered + patient_payable_total
    patient_payable_total = round(deductible_applied + copay_applied + sum_insured_shortfall, 2)

    if sum_insured == 0:
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="sum_insured",
                title="Available Sum Insured",
                status="fail",
                detail="Available Sum Insured is ₹0.00; no amount can be covered by the policy.",
            )
        )
    elif sum_insured_shortfall > 0:
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="sum_insured",
                title="Available Sum Insured",
                status="warning",
                detail=(
                    f"Eligible post-deductible/co-pay amount ({format_inr(after_copay)}) exceeds Sum Insured "
                    f"({format_inr(sum_insured)}) by {format_inr(sum_insured_shortfall)}."
                ),
            )
        )
    else:
        checks.append(
            PolicyVerificationCheckSchema(
                check_key="sum_insured",
                title="Available Sum Insured",
                status="pass",
                detail=(
                    f"Estimated covered amount ({format_inr(estimated_covered)}) is within Sum Insured "
                    f"({format_inr(sum_insured)}); estimated remaining balance: {format_inr(remaining_balance)}."
                ),
            )
        )

    # Distribute estimated_covered proportionally across rows with base_eligible > 0
    eligible_indices = [idx for idx, r in enumerate(raw_rows) if r["base_eligible"] > 0]
    allocated_amounts = [0.0] * len(raw_rows)
    if raw_eligible_sum > 0 and estimated_covered > 0 and eligible_indices:
        running = 0.0
        for pos, idx in enumerate(eligible_indices):
            if pos == len(eligible_indices) - 1:
                share = round(max(0.0, estimated_covered - running), 2)
            else:
                share = round(estimated_covered * (raw_rows[idx]["base_eligible"] / raw_eligible_sum), 2)
                running = round(running + share, 2)
            allocated_amounts[idx] = min(raw_rows[idx]["billed_amount"], share)

    breakdown = []
    for idx, r in enumerate(raw_rows):
        final_eligible = allocated_amounts[idx]
        patient_pay = round(max(0.0, r["billed_amount"] - final_eligible), 2)
        item_status = r["status"]
        explanation = r["explanation"]

        if item_status in {"Covered", "Partially Covered"} and r["billed_amount"] > 0:
            if final_eligible <= 0.0:
                item_status = "Not Covered"
                explanation = (
                    f"{explanation} (₹0.00 estimated insurer payout after applying policy deductible / sum insured limit.)"
                )
            elif final_eligible >= r["billed_amount"] - 0.01:
                item_status = "Covered"
            else:
                item_status = "Partially Covered"

        breakdown.append(
            CoverageBreakdownItemSchema(
                item_id=r["item_id"],
                service_name=r["service_name"],
                billed_amount=r["billed_amount"],
                coverage_status=item_status,
                base_eligible_amount=r["base_eligible"],
                eligible_amount=final_eligible,
                patient_payable=patient_pay,
                explanation=explanation,
                pre_auth_required=r["pre_auth_required"],
                reviewer_overridden=r["reviewer_overridden"],
            )
        )

    # Determine overall coverage status
    statuses = {b.coverage_status for b in breakdown}
    if not policy_complete and estimated_covered == 0:
        overall_status: CoverageStatus = "Requires Manual Verification"
    elif "Requires Manual Verification" in statuses and estimated_covered == 0:
        overall_status = "Requires Manual Verification"
    elif estimated_covered == 0:
        overall_status = "Not Covered"
    elif estimated_covered >= total_hospital_bill - 0.01 and statuses == {"Covered"} and policy_complete:
        overall_status = "Covered"
    elif not policy_complete and "Requires Manual Verification" in statuses:
        overall_status = "Requires Manual Verification"
    else:
        overall_status = "Partially Covered"

    summary = CoverageSummarySchema(
        total_hospital_bill=total_hospital_bill,
        estimated_covered_amount=estimated_covered,
        estimated_non_covered_amount=estimated_non_covered,
        patient_payable_amount=patient_payable_total,
        remaining_insurance_balance=remaining_balance,
        coverage_status=overall_status,
        deductible_applied=deductible_applied,
        copay_applied=copay_applied,
        sum_insured_shortfall=sum_insured_shortfall,
    )
    return summary, breakdown


def _persist_insurance_evaluation(
    policy: InsurancePolicyInputSchema,
    policy_complete: bool,
    summary: CoverageSummarySchema,
    audit_id: str | None = None,
    db: Session | None = None,
) -> str:
    """Persist non-sensitive insurance evaluation summary metrics (omitting policy numbers/patient info)."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        evaluation_id = f"INS-{uuid4().hex[:8].upper()}"
        audited_bill_pk: int | None = None
        if audit_id:
            bill_row = session.execute(
                select(AuditedBill).where(AuditedBill.audit_id == audit_id)
            ).scalar_one_or_none()
            if bill_row:
                audited_bill_pk = bill_row.id

        row = InsuranceEvaluation(
            evaluation_id=evaluation_id,
            audited_bill_id=audited_bill_pk,
            provider_name=policy.provider_name,
            policy_type=policy.policy_type,
            network_status=policy.network_status,
            policy_complete=policy_complete,
            coverage_status=summary.coverage_status,
            currency="INR",
            total_hospital_bill=summary.total_hospital_bill,
            estimated_covered_amount=summary.estimated_covered_amount,
            estimated_non_covered_amount=summary.estimated_non_covered_amount,
            patient_payable_amount=summary.patient_payable_amount,
            remaining_insurance_balance=summary.remaining_insurance_balance,
            deductible_applied=summary.deductible_applied,
            copay_applied=summary.copay_applied,
            sum_insured_shortfall=summary.sum_insured_shortfall,
        )
        session.add(row)
        session.commit()
        return evaluation_id
    finally:
        if owns_session:
            session.close()


def run_insurance_coverage_check(
    request: InsuranceCheckRequestSchema,
    db: Session | None = None,
) -> InsuranceCheckResponseSchema:
    """Verify reviewed hospital bill line items against entered policy details."""
    rules = _load_insurance_rules()
    validation = validate_policy(request.policy)
    policy = validation.normalized_policy

    pre_auth_keywords = rules.get("pre_auth_keywords", [])
    pre_auth_threshold = float(rules.get("pre_auth_amount_threshold_inr", 10000.0))

    pre_auth_flags = []
    for item in request.line_items:
        billed = _resolve_billed_amount(item)
        norm = normalize_service_name(item.service_name)
        requires_pre_auth = _match_keyword(norm, pre_auth_keywords) or billed >= pre_auth_threshold
        pre_auth_flags.append(requires_pre_auth)

    checks, policy_inactive, initial_waiting_active, start_dt, bill_dt = _evaluate_policy_level_checks(
        policy=policy,
        validation=validation,
        bill_date_raw=request.header.bill_date,
        rules=rules,
        any_pre_auth_item=any(pre_auth_flags),
    )

    exclusions = rules.get("non_covered_exclusions", [])
    partial_rules = rules.get("partial_coverage_rules", [])
    waiting_rules = rules.get("specific_waiting_period_rules", [])
    covered_keywords = rules.get("covered_clinical_keywords", [])

    raw_rows: list[dict] = []
    for idx, item in enumerate(request.line_items):
        billed = _resolve_billed_amount(item)
        norm = normalize_service_name(item.service_name)
        requires_pre_auth = pre_auth_flags[idx]

        # 1. Policy expired / inactive
        if policy_inactive:
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Not Covered",
                    "base_eligible": 0.0,
                    "pre_auth_required": requires_pre_auth,
                    "reviewer_overridden": False,
                    "explanation": "Bill date falls outside the entered policy start and expiry dates (estimated not covered).",
                }
            )
            continue

        # 2. Missing essential policy details
        essential_missing = [
            f for f in validation.missing_fields
            if f in {"provider_name", "policy_number", "sum_insured", "policy_start_date", "policy_expiry_date"}
        ]
        if essential_missing:
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Requires Manual Verification",
                    "base_eligible": 0.0,
                    "pre_auth_required": requires_pre_auth,
                    "reviewer_overridden": False,
                    "explanation": (
                        f"Incomplete policy information ({', '.join(f.replace('_', ' ') for f in essential_missing)}). "
                        "Provide full policy details or verify directly with the insurer."
                    ),
                }
            )
            continue

        # 3. Non-covered policy exclusion
        matched_excl = next((r for r in exclusions if _match_keyword(norm, r.get("keywords", []))), None)
        if matched_excl:
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Not Covered",
                    "base_eligible": 0.0,
                    "pre_auth_required": requires_pre_auth,
                    "reviewer_overridden": False,
                    "explanation": f"{matched_excl['reason']} (Illustrative sample rule — confirm against policy wordings.)",
                }
            )
            continue

        # 4. Initial 30-day waiting period
        if initial_waiting_active:
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Requires Manual Verification",
                    "base_eligible": 0.0,
                    "pre_auth_required": requires_pre_auth,
                    "reviewer_overridden": False,
                    "explanation": (
                        "Bill falls within the illustrative 30-day initial waiting period for non-emergency care. "
                        "Verify whether accidental injury or waiver applies."
                    ),
                }
            )
            continue

        # 5. Specific procedure waiting period (e.g., 24-month elective procedures)
        matched_wait = next((w for w in waiting_rules if _match_keyword(norm, w.get("keywords", []))), None)
        if matched_wait and start_dt and not policy.is_emergency:
            elapsed_months = _months_between(start_dt, bill_dt)
            req_months = int(matched_wait.get("waiting_months", 24))
            if elapsed_months < req_months:
                raw_rows.append(
                    {
                        "item_id": item.item_id,
                        "service_name": item.service_name,
                        "billed_amount": billed,
                        "status": "Requires Manual Verification",
                        "base_eligible": 0.0,
                        "pre_auth_required": requires_pre_auth,
                        "reviewer_overridden": False,
                        "explanation": (
                            f"{matched_wait['reason']} Policy age (~{max(0, elapsed_months)} months) is below "
                            f"the illustrative {req_months}-month waiting period; verify continuous prior coverage."
                        ),
                    }
                )
                continue

        # 6. Pre-authorization unconfirmed for high-value / specialized service
        if requires_pre_auth and not policy.pre_auth_confirmed:
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Requires Manual Verification",
                    "base_eligible": 0.0,
                    "pre_auth_required": True,
                    "reviewer_overridden": False,
                    "explanation": (
                        "Service meets illustrative pre-authorization criteria (specialized procedure or >= ₹10,000.00), "
                        "and pre-authorization is not marked as confirmed."
                    ),
                }
            )
            continue

        # 7. Partial coverage sub-limit rules
        matched_partial = next((p for p in partial_rules if _match_keyword(norm, p.get("keywords", []))), None)
        if matched_partial:
            ratio = float(matched_partial.get("covered_ratio", 0.5))
            base_elig = round(billed * ratio, 2)
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Partially Covered",
                    "base_eligible": base_elig,
                    "pre_auth_required": requires_pre_auth,
                    "reviewer_overridden": False,
                    "explanation": matched_partial["reason"],
                }
            )
            continue

        # 8. Out-of-network or unknown network caution on clinical items
        is_clinical = _match_keyword(norm, covered_keywords)
        if policy.network_status == "unknown":
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Requires Manual Verification",
                    "base_eligible": 0.0,
                    "pre_auth_required": requires_pre_auth,
                    "reviewer_overridden": False,
                    "explanation": (
                        "Hospital network status is unknown. Verify whether the hospital is in-network or eligible for reimbursement."
                    ),
                }
            )
        elif is_clinical:
            net_note = (
                "Estimated eligible for reimbursement review (Out-of-Network)."
                if policy.network_status == "out_of_network"
                else "Estimated covered medical service under illustrative clinical coverage rules (subject to deductible/co-pay)."
            )
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Covered",
                    "base_eligible": billed,
                    "pre_auth_required": requires_pre_auth,
                    "reviewer_overridden": False,
                    "explanation": net_note,
                }
            )
        else:
            raw_rows.append(
                {
                    "item_id": item.item_id,
                    "service_name": item.service_name,
                    "billed_amount": billed,
                    "status": "Requires Manual Verification",
                    "base_eligible": 0.0,
                    "pre_auth_required": requires_pre_auth,
                    "reviewer_overridden": False,
                    "explanation": (
                        "Item did not match an illustrative clinical or exclusion category; confirm coverage manually against policy terms."
                    ),
                }
            )

    summary, breakdown = _allocate_financials(
        raw_rows=raw_rows,
        policy=policy,
        policy_complete=validation.is_complete,
        policy_inactive=policy_inactive,
        checks=checks,
    )

    evaluation_id = _persist_insurance_evaluation(
        policy=policy,
        policy_complete=validation.is_complete,
        summary=summary,
        audit_id=request.audit_id,
        db=db,
    )

    return InsuranceCheckResponseSchema(
        evaluation_id=evaluation_id,
        currency="INR",
        currency_symbol="₹",
        disclaimer=(
            "Estimated Coverage Only: Calculations use illustrative sample policy rules and entered policy parameters. "
            "This does NOT represent official insurer verification or guarantee claim approval or reimbursement."
        ),
        uses_illustrative_rules=True,
        policy_complete=validation.is_complete,
        missing_policy_fields=validation.missing_fields,
        summary=summary,
        checks=checks,
        breakdown=breakdown,
    )


def apply_insurance_review_overrides(
    request: InsuranceReviewRequestSchema,
    db: Session | None = None,
) -> InsuranceCheckResponseSchema:
    """Apply manual reviewer coverage overrides and recalculate INR summary totals."""
    rules = _load_insurance_rules()
    validation = validate_policy(request.policy)
    policy = validation.normalized_policy

    override_map: dict[str, CoverageDecisionOverrideSchema] = {
        ov.item_id: ov for ov in request.overrides
    }

    checks, policy_inactive, _, _, _ = _evaluate_policy_level_checks(
        policy=policy,
        validation=validation,
        bill_date_raw=request.header.bill_date,
        rules=rules,
        any_pre_auth_item=any(row.pre_auth_required for row in request.breakdown),
    )

    raw_rows: list[dict] = []
    for row in request.breakdown:
        override = override_map.get(row.item_id)
        if override:
            new_status = override.coverage_status
            if new_status in {"Not Covered", "Requires Manual Verification"}:
                base_elig = 0.0
            elif override.eligible_amount is not None:
                base_elig = min(row.billed_amount, round(override.eligible_amount, 2))
            elif new_status == "Partially Covered":
                base_elig = round(row.billed_amount * 0.5, 2)
            else:
                base_elig = row.billed_amount

            raw_rows.append(
                {
                    "item_id": row.item_id,
                    "service_name": row.service_name,
                    "billed_amount": row.billed_amount,
                    "status": new_status,
                    "base_eligible": base_elig,
                    "pre_auth_required": row.pre_auth_required,
                    "reviewer_overridden": True,
                    "explanation": f"Reviewer updated coverage decision to '{new_status}'.",
                }
            )
        else:
            if row.coverage_status in {"Not Covered", "Requires Manual Verification"}:
                base_elig = 0.0
            elif row.base_eligible_amount > 0:
                base_elig = row.base_eligible_amount
            else:
                base_elig = row.billed_amount if row.coverage_status == "Covered" else row.eligible_amount

            preserved_status = (
                "Covered"
                if row.coverage_status in {"Partially Covered", "Not Covered"} and row.base_eligible_amount >= row.billed_amount - 0.01
                else row.coverage_status
            )

            raw_rows.append(
                {
                    "item_id": row.item_id,
                    "service_name": row.service_name,
                    "billed_amount": row.billed_amount,
                    "status": preserved_status,
                    "base_eligible": base_elig,
                    "pre_auth_required": row.pre_auth_required,
                    "reviewer_overridden": row.reviewer_overridden,
                    "explanation": row.explanation,
                }
            )

    summary, breakdown = _allocate_financials(
        raw_rows=raw_rows,
        policy=policy,
        policy_complete=validation.is_complete,
        policy_inactive=policy_inactive,
        checks=checks,
    )

    evaluation_id = _persist_insurance_evaluation(
        policy=policy,
        policy_complete=validation.is_complete,
        summary=summary,
        audit_id=request.audit_id,
        db=db,
    )

    return InsuranceCheckResponseSchema(
        evaluation_id=evaluation_id,
        currency="INR",
        currency_symbol="₹",
        disclaimer=(
            "Estimated Coverage Only: Reflects manual reviewer overrides alongside entered policy parameters. "
            "This does NOT guarantee claim approval or reimbursement by the insurer."
        ),
        uses_illustrative_rules=True,
        policy_complete=validation.is_complete,
        missing_policy_fields=validation.missing_fields,
        summary=summary,
        checks=checks,
        breakdown=breakdown,
    )
