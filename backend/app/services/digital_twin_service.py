"""Business logic for Innovation 3: Patient Financial Digital Twin.

Guardrails enforced by this service:
1. Pseudonymous patient IDs only; never stores or exposes PII or raw policy numbers.
2. Explicit authorisation required before linking any existing billing, insurance, or Guardian record.
3. Duplicate links and multiple insurance evaluations/Guardian sessions on the same underlying
   AuditedBill are deduplicated so historical expenses and utilisation cannot be inflated.
4. Policy-year boundaries and missing policy inputs are explicitly tracked without inventing defaults.
5. Strictly separates actual verified records, insurance estimates, and hypothetical projections.
6. What-If simulations never mutate billing, insurance, or Guardian tables.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditedBill
from app.models.digital_twin import (
    DigitalTwinProfile,
    DigitalTwinRecordLink,
    DigitalTwinScenario,
)
from app.models.guardian import GuardianSession
from app.models.insurance import InsuranceEvaluation
from app.schemas.digital_twin import (
    ActualVerifiedFinancialsSchema,
    DigitalTwinCreateRequestSchema,
    DigitalTwinProfileResponseSchema,
    DigitalTwinScenariosResponseSchema,
    DigitalTwinSimulateRequestSchema,
    InsuranceEstimatesSummarySchema,
    LinkedBillSummarySchema,
    LinkedEvaluationSummarySchema,
    LinkedGuardianSummarySchema,
    LinkingReportSchema,
    ScenarioCalculationSchema,
)

_GUARANTEE_DISCLAIMER = (
    "Insurance figures are deterministic coverage estimates derived from entered policy parameters "
    "and linked evaluations. They do NOT represent guaranteed insurer payouts or claim approvals."
)
_CLINICAL_DISCLAIMER = (
    "Financial projections are strictly non-clinical cost models and do NOT provide medical advice "
    "or treatment recommendations."
)
_SEPARATION_DISCLAIMER = (
    "Actual verified records, insurance estimates, and hypothetical What-If projections are stored "
    "and displayed separately; simulations never modify hospital bill or insurance records."
)

_ISO_DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _round2(value: float) -> float:
    return round(float(value), 2)


def _parse_iso_date_prefix(raw_date: str | None) -> date | None:
    if not raw_date:
        return None
    match = _ISO_DATE_PREFIX_RE.match(raw_date.strip())
    if not match:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def _classify_effective_date(
    effective_date: date | None,
    policy_start: date | None,
    policy_end: date | None,
) -> tuple[bool | None, str]:
    if policy_start is None or policy_end is None:
        if effective_date is None:
            return None, "policy_year_unbounded_undated"
        return None, "policy_year_unbounded"
    if effective_date is None:
        return False, "undated_missing_bill_date"
    if policy_start <= effective_date <= policy_end:
        return True, "within_active_policy_year"
    return False, "outside_active_policy_year"


def _collect_missing_policy_fields(profile: DigitalTwinProfile) -> list[str]:
    missing: list[str] = []
    if not profile.provider_name:
        missing.append("provider_name")
    if not profile.policy_type:
        missing.append("policy_type")
    if not profile.network_status or profile.network_status == "unknown":
        missing.append("network_status")
    if not profile.policy_year_start:
        missing.append("policy_year_start")
    if not profile.policy_year_end:
        missing.append("policy_year_end")
    if profile.annual_sum_insured is None:
        missing.append("annual_sum_insured")
    if profile.annual_deductible is None:
        missing.append("annual_deductible")
    if profile.copay_percentage is None:
        missing.append("copay_percentage")
    return missing


def _validate_and_attach_links(
    db: Session,
    profile: DigitalTwinProfile,
    payload: DigitalTwinCreateRequestSchema,
) -> LinkingReportSchema:
    report = LinkingReportSchema()
    has_requested_links = bool(payload.audit_ids or payload.evaluation_ids or payload.session_ids)
    if not has_requested_links:
        return report

    if not payload.authorization_confirmed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Explicit patient/user authorisation (authorization_confirmed=true) is required "
                "before linking any billing, insurance, or Guardian records."
            ),
        )

    existing_links = db.scalars(
        select(DigitalTwinRecordLink).where(DigitalTwinRecordLink.profile_id == profile.id)
    ).all()
    existing_keys = {(link.record_type, link.external_ref_id) for link in existing_links}
    linked_eval_bill_ids = {
        link.underlying_audited_bill_id
        for link in existing_links
        if link.record_type == "insurance_evaluation" and link.underlying_audited_bill_id is not None
    }
    linked_guardian_bill_ids = {
        link.underlying_audited_bill_id
        for link in existing_links
        if link.record_type == "guardian_session" and link.underlying_audited_bill_id is not None
    }

    for raw_audit_id in payload.audit_ids:
        audit_id = raw_audit_id.strip()
        if not audit_id:
            continue
        bill = db.scalar(select(AuditedBill).where(AuditedBill.audit_id == audit_id))
        if bill is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Authorised bill reference '{audit_id}' was not found.",
            )
        key = ("audited_bill", audit_id)
        if key in existing_keys:
            report.duplicate_links_skipped.append(f"audited_bill:{audit_id}")
            continue
        link = DigitalTwinRecordLink(
            profile_id=profile.id,
            patient_id=profile.patient_id,
            record_type="audited_bill",
            external_ref_id=audit_id,
            audited_bill_id=bill.id,
            underlying_audited_bill_id=bill.id,
            authorization_confirmed=True,
            authorization_reference=payload.authorization_reference,
        )
        db.add(link)
        existing_keys.add(key)
        report.newly_linked_audits.append(audit_id)

    for raw_eval_id in payload.evaluation_ids:
        eval_id = raw_eval_id.strip()
        if not eval_id:
            continue
        evaluation = db.scalar(
            select(InsuranceEvaluation).where(InsuranceEvaluation.evaluation_id == eval_id)
        )
        if evaluation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Authorised insurance evaluation '{eval_id}' was not found.",
            )
        key = ("insurance_evaluation", eval_id)
        if key in existing_keys:
            report.duplicate_links_skipped.append(f"insurance_evaluation:{eval_id}")
            continue
        if (
            evaluation.audited_bill_id is not None
            and evaluation.audited_bill_id in linked_eval_bill_ids
        ):
            report.duplicate_bill_evaluations_skipped.append(eval_id)
            continue
        link = DigitalTwinRecordLink(
            profile_id=profile.id,
            patient_id=profile.patient_id,
            record_type="insurance_evaluation",
            external_ref_id=eval_id,
            insurance_evaluation_id=evaluation.id,
            underlying_audited_bill_id=evaluation.audited_bill_id,
            authorization_confirmed=True,
            authorization_reference=payload.authorization_reference,
        )
        db.add(link)
        existing_keys.add(key)
        if evaluation.audited_bill_id is not None:
            linked_eval_bill_ids.add(evaluation.audited_bill_id)
        report.newly_linked_evaluations.append(eval_id)

    for raw_session_id in payload.session_ids:
        session_id = raw_session_id.strip()
        if not session_id:
            continue
        gs = db.scalar(
            select(GuardianSession).where(GuardianSession.session_id == session_id)
        )
        if gs is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Authorised Guardian session '{session_id}' was not found.",
            )
        key = ("guardian_session", session_id)
        if key in existing_keys:
            report.duplicate_links_skipped.append(f"guardian_session:{session_id}")
            continue
        if gs.audited_bill_id is not None and gs.audited_bill_id in linked_guardian_bill_ids:
            report.duplicate_bill_sessions_skipped.append(session_id)
            continue
        link = DigitalTwinRecordLink(
            profile_id=profile.id,
            patient_id=profile.patient_id,
            record_type="guardian_session",
            external_ref_id=session_id,
            guardian_session_id=gs.id,
            underlying_audited_bill_id=gs.audited_bill_id,
            authorization_confirmed=True,
            authorization_reference=payload.authorization_reference,
        )
        db.add(link)
        existing_keys.add(key)
        if gs.audited_bill_id is not None:
            linked_guardian_bill_ids.add(gs.audited_bill_id)
        report.newly_linked_sessions.append(session_id)

    return report


def _build_profile_response(
    db: Session,
    profile: DigitalTwinProfile,
    linking_report: LinkingReportSchema | None = None,
) -> DigitalTwinProfileResponseSchema:
    links = db.scalars(
        select(DigitalTwinRecordLink)
        .where(DigitalTwinRecordLink.profile_id == profile.id)
        .order_by(DigitalTwinRecordLink.id.asc())
    ).all()

    policy_start = _parse_iso_date_prefix(profile.policy_year_start)
    policy_end = _parse_iso_date_prefix(profile.policy_year_end)
    bounded = policy_start is not None and policy_end is not None
    policy_boundary_status = (
        "bounded_policy_year" if bounded else "unbounded_missing_policy_year"
    )
    missing_policy_fields = _collect_missing_policy_fields(profile)

    bill_db_ids = [lnk.audited_bill_id for lnk in links if lnk.record_type == "audited_bill" and lnk.audited_bill_id]
    eval_db_ids = [
        lnk.insurance_evaluation_id
        for lnk in links
        if lnk.record_type == "insurance_evaluation" and lnk.insurance_evaluation_id
    ]
    guardian_db_ids = [
        lnk.guardian_session_id
        for lnk in links
        if lnk.record_type == "guardian_session" and lnk.guardian_session_id
    ]

    bills_by_id = (
        {
            b.id: b
            for b in db.scalars(select(AuditedBill).where(AuditedBill.id.in_(bill_db_ids))).all()
        }
        if bill_db_ids
        else {}
    )
    evals_by_id = (
        {
            ev.id: ev
            for ev in db.scalars(
                select(InsuranceEvaluation).where(InsuranceEvaluation.id.in_(eval_db_ids))
            ).all()
        }
        if eval_db_ids
        else {}
    )
    guardians_by_id = (
        {
            gs.id: gs
            for gs in db.scalars(
                select(GuardianSession).where(GuardianSession.id.in_(guardian_db_ids))
            ).all()
        }
        if guardian_db_ids
        else {}
    )

    # Fetch any underlying bills needed to resolve bill_date/audit_id for linked evaluations
    eval_bill_ids = {
        ev.audited_bill_id for ev in evals_by_id.values() if ev.audited_bill_id is not None
    } - set(bills_by_id.keys())
    extra_bills_by_id = (
        {
            b.id: b
            for b in db.scalars(select(AuditedBill).where(AuditedBill.id.in_(eval_bill_ids))).all()
        }
        if eval_bill_ids
        else {}
    )
    all_referenced_bills = {**bills_by_id, **extra_bills_by_id}

    linked_bills: list[LinkedBillSummarySchema] = []
    seen_bill_ids: set[int] = set()
    total_billed_all = 0.0
    total_billed_active_year = 0.0
    total_potential_disputed = 0.0
    total_confirmed_disputed = 0.0
    active_year_bills_count = 0
    outside_year_bills_count = 0
    undated_bills_count = 0

    for lnk in links:
        if lnk.record_type != "audited_bill" or lnk.audited_bill_id is None:
            continue
        if lnk.audited_bill_id in seen_bill_ids:
            continue
        bill = bills_by_id.get(lnk.audited_bill_id)
        if bill is None:
            continue
        seen_bill_ids.add(bill.id)

        eff_date = _parse_iso_date_prefix(bill.bill_date)
        in_year, classification = _classify_effective_date(eff_date, policy_start, policy_end)

        total_billed_all += float(bill.total_bill_amount)
        total_potential_disputed += float(bill.potential_disputed_amount)
        total_confirmed_disputed += float(bill.confirmed_disputed_amount)

        if classification == "within_active_policy_year" or classification == "policy_year_unbounded":
            active_year_bills_count += 1
            total_billed_active_year += float(bill.total_bill_amount)
        elif classification == "outside_active_policy_year":
            outside_year_bills_count += 1
        else:
            undated_bills_count += 1

        linked_bills.append(
            LinkedBillSummarySchema(
                audit_id=bill.audit_id,
                hospital_name=bill.hospital_name,
                bill_number=bill.bill_number,
                bill_date=bill.bill_date,
                effective_date=eff_date.isoformat() if eff_date else None,
                in_active_policy_year=in_year,
                policy_year_classification=classification,
                total_bill_amount=_round2(bill.total_bill_amount),
                potential_disputed_amount=_round2(bill.potential_disputed_amount),
                confirmed_disputed_amount=_round2(bill.confirmed_disputed_amount),
                audit_status=bill.audit_status,
            )
        )

    linked_evaluations: list[LinkedEvaluationSummarySchema] = []
    seen_eval_ids: set[int] = set()
    seen_eval_bill_ids: set[int] = set()
    active_year_eval_count = 0
    outside_year_eval_count = 0
    undated_eval_count = 0
    cum_covered_all = 0.0
    cum_covered_year = 0.0
    cum_non_covered_year = 0.0
    cum_deductible_year = 0.0
    cum_copay_year = 0.0
    cum_payable_year = 0.0
    eval_warnings: list[str] = []

    for lnk in links:
        if lnk.record_type != "insurance_evaluation" or lnk.insurance_evaluation_id is None:
            continue
        if lnk.insurance_evaluation_id in seen_eval_ids:
            continue
        ev = evals_by_id.get(lnk.insurance_evaluation_id)
        if ev is None:
            continue
        if ev.audited_bill_id is not None and ev.audited_bill_id in seen_eval_bill_ids:
            eval_warnings.append(
                f"Skipped duplicate insurance evaluation '{ev.evaluation_id}' referencing the same underlying bill."
            )
            continue
        seen_eval_ids.add(ev.id)
        if ev.audited_bill_id is not None:
            seen_eval_bill_ids.add(ev.audited_bill_id)

        linked_bill = all_referenced_bills.get(ev.audited_bill_id) if ev.audited_bill_id else None
        if linked_bill is not None:
            eff_date = _parse_iso_date_prefix(linked_bill.bill_date)
        else:
            eff_date = ev.created_at.date() if ev.created_at else None

        in_year, classification = _classify_effective_date(eff_date, policy_start, policy_end)
        cum_covered_all += float(ev.estimated_covered_amount)

        if classification in ("within_active_policy_year", "policy_year_unbounded"):
            active_year_eval_count += 1
            cum_covered_year += float(ev.estimated_covered_amount)
            cum_non_covered_year += float(ev.estimated_non_covered_amount)
            cum_deductible_year += float(ev.deductible_applied)
            cum_copay_year += float(ev.copay_applied)
            cum_payable_year += float(ev.patient_payable_amount)
        elif classification == "outside_active_policy_year":
            outside_year_eval_count += 1
        else:
            undated_eval_count += 1

        linked_evaluations.append(
            LinkedEvaluationSummarySchema(
                evaluation_id=ev.evaluation_id,
                linked_audit_id=linked_bill.audit_id if linked_bill else None,
                provider_name=ev.provider_name,
                policy_type=ev.policy_type,
                network_status=ev.network_status,
                coverage_status=ev.coverage_status,
                effective_date=eff_date.isoformat() if eff_date else None,
                in_active_policy_year=in_year,
                policy_year_classification=classification,
                total_hospital_bill=_round2(ev.total_hospital_bill),
                estimated_covered_amount=_round2(ev.estimated_covered_amount),
                estimated_non_covered_amount=_round2(ev.estimated_non_covered_amount),
                patient_payable_amount=_round2(ev.patient_payable_amount),
                deductible_applied=_round2(ev.deductible_applied),
                copay_applied=_round2(ev.copay_applied),
                sum_insured_shortfall=_round2(ev.sum_insured_shortfall),
            )
        )

    linked_guardians: list[LinkedGuardianSummarySchema] = []
    seen_guardian_ids: set[int] = set()
    seen_guardian_bill_ids: set[int] = set()
    guardian_confirmed = 0.0
    guardian_potential = 0.0
    guardian_unverified = 0.0
    guardian_baseline = 0.0

    for lnk in links:
        if lnk.record_type != "guardian_session" or lnk.guardian_session_id is None:
            continue
        if lnk.guardian_session_id in seen_guardian_ids:
            continue
        gs = guardians_by_id.get(lnk.guardian_session_id)
        if gs is None:
            continue
        if gs.audited_bill_id is not None and gs.audited_bill_id in seen_guardian_bill_ids:
            continue
        seen_guardian_ids.add(gs.id)
        if gs.audited_bill_id is not None:
            seen_guardian_bill_ids.add(gs.audited_bill_id)

        guardian_confirmed += float(gs.confirmed_financial_amount)
        guardian_potential += float(gs.potential_financial_impact)
        guardian_unverified += float(gs.unverified_amount)
        guardian_baseline += float(gs.verified_baseline_amount)

        linked_guardians.append(
            LinkedGuardianSummarySchema(
                session_id=gs.session_id,
                bill_reference=gs.bill_reference,
                linked_audit_id=gs.linked_audit_id,
                linked_evaluation_id=gs.linked_evaluation_id,
                session_status=gs.session_status,
                human_approved=bool(gs.human_approved),
                total_billed_amount=_round2(gs.total_billed_amount),
                confirmed_financial_amount=_round2(gs.confirmed_financial_amount),
                potential_financial_impact=_round2(gs.potential_financial_impact),
                unverified_amount=_round2(gs.unverified_amount),
                verified_baseline_amount=_round2(gs.verified_baseline_amount),
            )
        )

    # Policy-year utilisation metrics — NEVER invent defaults when profile limits are None
    utilised_sum_insured: float | None = None
    remaining_sum_insured: float | None = None
    utilisation_percentage: float | None = None
    shortfall_in_year = 0.0

    if profile.annual_sum_insured is not None:
        annual_limit = float(profile.annual_sum_insured)
        utilised_sum_insured = _round2(min(annual_limit, cum_covered_year))
        remaining_sum_insured = _round2(max(0.0, annual_limit - utilised_sum_insured))
        utilisation_percentage = (
            _round2((utilised_sum_insured / annual_limit) * 100.0) if annual_limit > 0 else 0.0
        )
        shortfall_in_year = _round2(max(0.0, cum_covered_year - annual_limit))
    else:
        eval_warnings.append(
            "annual_sum_insured is not provided; remaining sum insured and utilisation percentage cannot be computed."
        )

    remaining_annual_deductible: float | None = None
    deductible_absorbed = _round2(cum_deductible_year)
    if profile.annual_deductible is not None:
        ded_limit = float(profile.annual_deductible)
        deductible_absorbed = _round2(min(ded_limit, cum_deductible_year))
        remaining_annual_deductible = _round2(max(0.0, ded_limit - deductible_absorbed))
    else:
        eval_warnings.append(
            "annual_deductible is not provided; remaining annual deductible is unknown."
        )

    if not bounded:
        eval_warnings.append(
            "policy_year_start and/or policy_year_end missing; evaluations are aggregated without policy-year boundary filtering."
        )
    if outside_year_eval_count > 0:
        eval_warnings.append(
            f"{outside_year_eval_count} linked insurance evaluation(s) fall outside the active policy year and were excluded from policy-year utilisation."
        )
    if undated_eval_count > 0:
        eval_warnings.append(
            f"{undated_eval_count} linked record(s) lack a valid bill_date and were excluded from bounded policy-year utilisation."
        )

    actual_notes: list[str] = []
    if len(linked_bills) == 0:
        actual_notes.append(
            "No hospital bills are linked yet. Totals remain ₹0.00 until records are explicitly authorised and linked."
        )
    if outside_year_bills_count > 0:
        actual_notes.append(
            f"{outside_year_bills_count} linked bill(s) fall outside the active policy-year window and are counted under total_billed_all_linked only."
        )
    if undated_bills_count > 0:
        actual_notes.append(
            f"{undated_bills_count} linked bill(s) lack a YYYY-MM-DD bill_date and are excluded from bounded policy-year spend."
        )
    if len(linked_guardians) > 0:
        actual_notes.append(
            "Guardian financial figures are reported separately and never added on top of AuditedBill totals."
        )

    actual_financials = ActualVerifiedFinancialsSchema(
        currency=profile.currency,
        linked_bills_count=len(linked_bills),
        active_policy_year_bills_count=active_year_bills_count,
        outside_policy_year_bills_count=outside_year_bills_count,
        undated_bills_count=undated_bills_count,
        total_billed_all_linked=_round2(total_billed_all),
        total_billed_active_policy_year=_round2(total_billed_active_year),
        total_potential_disputed_amount=_round2(total_potential_disputed),
        total_confirmed_disputed_amount=_round2(total_confirmed_disputed),
        guardian_linked_sessions_count=len(linked_guardians),
        guardian_confirmed_financial_amount=_round2(guardian_confirmed),
        guardian_potential_financial_impact=_round2(guardian_potential),
        guardian_unverified_amount=_round2(guardian_unverified),
        guardian_verified_baseline_amount=_round2(guardian_baseline),
        notes=actual_notes,
    )

    insurance_estimates = InsuranceEstimatesSummarySchema(
        guarantee_disclaimer=_GUARANTEE_DISCLAIMER,
        currency=profile.currency,
        linked_evaluations_count=len(linked_evaluations),
        active_policy_year_evaluations_count=active_year_eval_count,
        outside_policy_year_evaluations_count=outside_year_eval_count,
        undated_evaluations_count=undated_eval_count,
        policy_boundary_status=policy_boundary_status,
        policy_complete=len(missing_policy_fields) == 0,
        missing_policy_fields=missing_policy_fields,
        annual_sum_insured=profile.annual_sum_insured,
        utilised_sum_insured=utilised_sum_insured,
        remaining_sum_insured=remaining_sum_insured,
        utilisation_percentage=utilisation_percentage,
        sum_insured_shortfall_in_year=shortfall_in_year,
        annual_deductible=profile.annual_deductible,
        deductible_absorbed_in_year=deductible_absorbed,
        remaining_annual_deductible=remaining_annual_deductible,
        copay_percentage=profile.copay_percentage,
        cumulative_estimated_covered_in_year=_round2(cum_covered_year),
        cumulative_estimated_non_covered_in_year=_round2(cum_non_covered_year),
        cumulative_copay_recorded_in_year=_round2(cum_copay_year),
        cumulative_estimated_patient_payable_in_year=_round2(cum_payable_year),
        cumulative_estimated_covered_all_linked=_round2(cum_covered_all),
        warnings=eval_warnings,
    )

    return DigitalTwinProfileResponseSchema(
        patient_id=profile.patient_id,
        profile_label=profile.profile_label,
        currency=profile.currency,
        provider_name=profile.provider_name,
        policy_type=profile.policy_type,
        network_status=profile.network_status,
        policy_year_label=profile.policy_year_label,
        policy_year_start=profile.policy_year_start,
        policy_year_end=profile.policy_year_end,
        annual_sum_insured=profile.annual_sum_insured,
        annual_deductible=profile.annual_deductible,
        copay_percentage=profile.copay_percentage,
        room_rent_limit_per_day=profile.room_rent_limit_per_day,
        policy_conditions=profile.policy_conditions_json or {},
        authorization_confirmed=bool(profile.authorization_confirmed),
        authorization_reference=profile.authorization_reference,
        authorized_at=profile.authorized_at,
        actual_verified_financials=actual_financials,
        insurance_estimates=insurance_estimates,
        linked_bills=linked_bills,
        linked_evaluations=linked_evaluations,
        linked_guardian_sessions=linked_guardians,
        linking_report=linking_report,
        disclaimers=[_GUARANTEE_DISCLAIMER, _CLINICAL_DISCLAIMER, _SEPARATION_DISCLAIMER],
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


def create_or_update_digital_twin(
    payload: DigitalTwinCreateRequestSchema,
    db: Session,
) -> DigitalTwinProfileResponseSchema:
    """Create a pseudonymous Digital Twin profile or attach explicitly authorised links."""
    patient_id = payload.patient_id or f"PTW-{uuid.uuid4().hex[:10].upper()}"
    profile = db.scalar(
        select(DigitalTwinProfile).where(DigitalTwinProfile.patient_id == patient_id)
    )

    if profile is None:
        profile = DigitalTwinProfile(
            patient_id=patient_id,
            profile_label=payload.profile_label,
            currency=payload.currency,
            provider_name=payload.provider_name,
            policy_type=payload.policy_type,
            network_status=payload.network_status,
            policy_year_label=payload.policy_year_label,
            policy_year_start=payload.policy_year_start,
            policy_year_end=payload.policy_year_end,
            annual_sum_insured=payload.annual_sum_insured,
            annual_deductible=payload.annual_deductible,
            copay_percentage=payload.copay_percentage,
            room_rent_limit_per_day=payload.room_rent_limit_per_day,
            policy_conditions_json=dict(payload.policy_conditions),
            authorization_confirmed=payload.authorization_confirmed,
            authorization_reference=payload.authorization_reference,
            authorized_at=_utcnow() if payload.authorization_confirmed else None,
        )
        db.add(profile)
        db.flush()
    else:
        updatable = {
            "profile_label": payload.profile_label,
            "currency": payload.currency,
            "provider_name": payload.provider_name,
            "policy_type": payload.policy_type,
            "network_status": payload.network_status,
            "policy_year_label": payload.policy_year_label,
            "policy_year_start": payload.policy_year_start,
            "policy_year_end": payload.policy_year_end,
            "annual_sum_insured": payload.annual_sum_insured,
            "annual_deductible": payload.annual_deductible,
            "copay_percentage": payload.copay_percentage,
            "room_rent_limit_per_day": payload.room_rent_limit_per_day,
        }
        for field_name, field_value in updatable.items():
            if field_name in payload.model_fields_set:
                setattr(profile, field_name, field_value)
        if "policy_conditions" in payload.model_fields_set:
            profile.policy_conditions_json = dict(payload.policy_conditions)
        if payload.authorization_confirmed:
            profile.authorization_confirmed = True
            profile.authorized_at = profile.authorized_at or _utcnow()
            if payload.authorization_reference:
                profile.authorization_reference = payload.authorization_reference
        profile.updated_at = _utcnow()
        db.flush()

    report = _validate_and_attach_links(db, profile, payload)
    db.commit()
    db.refresh(profile)
    return _build_profile_response(db, profile, linking_report=report)


def get_digital_twin_profile(
    patient_id: str,
    db: Session,
) -> DigitalTwinProfileResponseSchema:
    """Retrieve hydrated Patient Financial Digital Twin using only actual linked records."""
    profile = db.scalar(
        select(DigitalTwinProfile).where(DigitalTwinProfile.patient_id == patient_id)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Digital Twin profile for patient_id '{patient_id}' was not found.",
        )
    return _build_profile_response(db, profile)


def _scenario_model_to_schema(row: DigitalTwinScenario) -> ScenarioCalculationSchema:
    res = row.results_json or {}
    return ScenarioCalculationSchema(
        scenario_id=row.scenario_id,
        patient_id=row.patient_id,
        scenario_name=row.scenario_name,
        scenario_type=row.scenario_type,
        data_source="hypothetical_simulation",
        is_hypothetical=True,
        is_estimate_only=True,
        calculation_complete=bool(res.get("calculation_complete", False)),
        missing_policy_fields_for_simulation=list(res.get("missing_policy_fields_for_simulation", [])),
        projected_bill_amount=_round2(row.projected_bill_amount),
        effective_bill_after_dispute=_round2(res.get("effective_bill_after_dispute", row.projected_bill_amount)),
        assumed_dispute_recovery_applied=_round2(res.get("assumed_dispute_recovery_applied", 0.0)),
        network_status_used=str(res.get("network_status_used", "unknown")),
        sum_insured_used=res.get("sum_insured_used"),
        deductible_limit_used=res.get("deductible_limit_used"),
        copay_percentage_used=res.get("copay_percentage_used"),
        starting_remaining_sum_insured=res.get("starting_remaining_sum_insured"),
        starting_remaining_deductible=res.get("starting_remaining_deductible"),
        projected_non_covered_exclusions=res.get("projected_non_covered_exclusions"),
        projected_out_of_network_penalty=res.get("projected_out_of_network_penalty"),
        projected_deductible_applied=res.get("projected_deductible_applied"),
        projected_copay_applied=res.get("projected_copay_applied"),
        projected_shortfall=row.projected_shortfall,
        projected_estimated_covered=row.projected_estimated_covered,
        projected_patient_out_of_pocket=row.projected_patient_out_of_pocket,
        post_scenario_remaining_balance=row.post_scenario_remaining_balance,
        delta_out_of_pocket_vs_actual_payable=res.get("delta_out_of_pocket_vs_actual_payable"),
        risk_level=res.get("risk_level", "incomplete_policy_data"),
        notes=row.notes,
        disclaimers=[_GUARANTEE_DISCLAIMER, _CLINICAL_DISCLAIMER, _SEPARATION_DISCLAIMER],
        created_at=row.created_at,
    )


def simulate_financial_scenario(
    payload: DigitalTwinSimulateRequestSchema,
    db: Session,
) -> ScenarioCalculationSchema:
    """Run deterministic What-If projection and persist without altering actual records."""
    profile = db.scalar(
        select(DigitalTwinProfile).where(DigitalTwinProfile.patient_id == payload.patient_id)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Digital Twin profile for patient_id '{payload.patient_id}' was not found.",
        )

    baseline = _build_profile_response(db, profile)
    est = baseline.insurance_estimates

    sum_insured_used = (
        payload.override_annual_sum_insured
        if payload.override_annual_sum_insured is not None
        else profile.annual_sum_insured
    )
    deductible_limit_used = (
        payload.override_annual_deductible
        if payload.override_annual_deductible is not None
        else profile.annual_deductible
    )
    copay_pct_used = (
        payload.override_copay_percentage
        if payload.override_copay_percentage is not None
        else profile.copay_percentage
    )
    network_used = payload.network_status_override or profile.network_status or "unknown"

    missing_for_sim: list[str] = []
    if sum_insured_used is None:
        missing_for_sim.append("annual_sum_insured")
    if deductible_limit_used is None:
        missing_for_sim.append("annual_deductible")
    if copay_pct_used is None:
        missing_for_sim.append("copay_percentage")

    dispute_recovery_applied = _round2(
        min(payload.projected_bill_amount, payload.assumed_dispute_recovery_amount)
    )
    effective_bill = _round2(max(0.0, payload.projected_bill_amount - dispute_recovery_applied))

    starting_remaining_sum: float | None = None
    starting_remaining_ded: float | None = None
    proj_non_covered: float | None = None
    proj_oon_penalty: float | None = None
    proj_deductible: float | None = None
    proj_copay: float | None = None
    proj_covered: float | None = None
    proj_shortfall: float | None = None
    proj_oop: float | None = None
    post_remaining: float | None = None
    delta_vs_actual: float | None = None

    calculation_complete = len(missing_for_sim) == 0
    if calculation_complete:
        assert sum_insured_used is not None
        assert deductible_limit_used is not None
        assert copay_pct_used is not None

        starting_remaining_sum = _round2(
            max(0.0, float(sum_insured_used) - est.cumulative_estimated_covered_in_year)
        )
        starting_remaining_ded = _round2(
            max(0.0, float(deductible_limit_used) - est.deductible_absorbed_in_year)
        )

        proj_non_covered = _round2(min(effective_bill, payload.projected_non_covered_amount))
        after_exclusions = max(0.0, effective_bill - proj_non_covered)

        if network_used == "out_of_network" and payload.out_of_network_penalty_pct > 0:
            proj_oon_penalty = _round2(
                after_exclusions * (payload.out_of_network_penalty_pct / 100.0)
            )
        else:
            proj_oon_penalty = 0.0

        eligible_before_deductible = max(0.0, after_exclusions - proj_oon_penalty)
        proj_deductible = _round2(min(eligible_before_deductible, starting_remaining_ded))
        eligible_after_deductible = max(0.0, eligible_before_deductible - proj_deductible)
        proj_copay = _round2(eligible_after_deductible * (float(copay_pct_used) / 100.0))
        insurer_claimable = max(0.0, eligible_after_deductible - proj_copay)

        proj_covered = _round2(min(insurer_claimable, starting_remaining_sum))
        proj_shortfall = _round2(max(0.0, insurer_claimable - proj_covered))
        proj_oop = _round2(
            proj_non_covered + proj_oon_penalty + proj_deductible + proj_copay + proj_shortfall
        )
        post_remaining = _round2(max(0.0, starting_remaining_sum - proj_covered))
        delta_vs_actual = _round2(proj_oop - est.cumulative_estimated_patient_payable_in_year)

        if proj_shortfall > 0 or post_remaining == 0:
            risk_level = "high_shortfall_risk"
        elif effective_bill > 0 and proj_oop >= (effective_bill * 0.35):
            risk_level = "moderate"
        else:
            risk_level = "low"
    else:
        risk_level = "incomplete_policy_data"

    scenario_id = f"SCN-{uuid.uuid4().hex[:10].upper()}"
    inputs_snapshot: dict[str, Any] = {
        "projected_bill_amount": _round2(payload.projected_bill_amount),
        "projected_non_covered_amount": _round2(payload.projected_non_covered_amount),
        "network_status_override": payload.network_status_override,
        "out_of_network_penalty_pct": payload.out_of_network_penalty_pct,
        "override_annual_sum_insured": payload.override_annual_sum_insured,
        "override_annual_deductible": payload.override_annual_deductible,
        "override_copay_percentage": payload.override_copay_percentage,
        "assumed_dispute_recovery_amount": _round2(payload.assumed_dispute_recovery_amount),
    }
    results_snapshot: dict[str, Any] = {
        "calculation_complete": calculation_complete,
        "missing_policy_fields_for_simulation": missing_for_sim,
        "effective_bill_after_dispute": effective_bill,
        "assumed_dispute_recovery_applied": dispute_recovery_applied,
        "network_status_used": network_used,
        "sum_insured_used": sum_insured_used,
        "deductible_limit_used": deductible_limit_used,
        "copay_percentage_used": copay_pct_used,
        "starting_remaining_sum_insured": starting_remaining_sum,
        "starting_remaining_deductible": starting_remaining_ded,
        "projected_non_covered_exclusions": proj_non_covered,
        "projected_out_of_network_penalty": proj_oon_penalty,
        "projected_deductible_applied": proj_deductible,
        "projected_copay_applied": proj_copay,
        "delta_out_of_pocket_vs_actual_payable": delta_vs_actual,
        "risk_level": risk_level,
    }

    row = DigitalTwinScenario(
        scenario_id=scenario_id,
        profile_id=profile.id,
        patient_id=profile.patient_id,
        scenario_name=payload.scenario_name.strip(),
        scenario_type=payload.scenario_type,
        is_hypothetical=True,
        projected_bill_amount=_round2(payload.projected_bill_amount),
        projected_estimated_covered=proj_covered,
        projected_patient_out_of_pocket=proj_oop,
        projected_shortfall=proj_shortfall,
        post_scenario_remaining_balance=post_remaining,
        inputs_json=inputs_snapshot,
        results_json=results_snapshot,
        notes=payload.notes,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _scenario_model_to_schema(row)


def list_digital_twin_scenarios(
    patient_id: str,
    db: Session,
) -> DigitalTwinScenariosResponseSchema:
    """Return actual baseline alongside persisted What-If scenarios for comparison."""
    profile = db.scalar(
        select(DigitalTwinProfile).where(DigitalTwinProfile.patient_id == patient_id)
    )
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Digital Twin profile for patient_id '{patient_id}' was not found.",
        )
    baseline = _build_profile_response(db, profile)
    rows = db.scalars(
        select(DigitalTwinScenario)
        .where(DigitalTwinScenario.profile_id == profile.id)
        .order_by(DigitalTwinScenario.created_at.desc(), DigitalTwinScenario.id.desc())
    ).all()
    scenarios = [_scenario_model_to_schema(r) for r in rows]

    complete_scenarios = [s for s in scenarios if s.calculation_complete and s.projected_patient_out_of_pocket is not None]
    lowest_oop = (
        min(complete_scenarios, key=lambda s: float(s.projected_patient_out_of_pocket or 0.0))
        if complete_scenarios
        else None
    )
    highest_oop = (
        max(complete_scenarios, key=lambda s: float(s.projected_patient_out_of_pocket or 0.0))
        if complete_scenarios
        else None
    )

    comparison_summary = {
        "total_scenarios_count": len(scenarios),
        "complete_scenarios_count": len(complete_scenarios),
        "lowest_estimated_out_of_pocket_scenario": (
            {
                "scenario_id": lowest_oop.scenario_id,
                "scenario_name": lowest_oop.scenario_name,
                "projected_patient_out_of_pocket": lowest_oop.projected_patient_out_of_pocket,
            }
            if lowest_oop
            else None
        ),
        "highest_estimated_out_of_pocket_scenario": (
            {
                "scenario_id": highest_oop.scenario_id,
                "scenario_name": highest_oop.scenario_name,
                "projected_patient_out_of_pocket": highest_oop.projected_patient_out_of_pocket,
            }
            if highest_oop
            else None
        ),
    }

    return DigitalTwinScenariosResponseSchema(
        patient_id=profile.patient_id,
        currency=profile.currency,
        actual_verified_financials=baseline.actual_verified_financials,
        insurance_estimates=baseline.insurance_estimates,
        hypothetical_projections=scenarios,
        comparison_summary=comparison_summary,
        disclaimers=[_GUARANTEE_DISCLAIMER, _CLINICAL_DISCLAIMER, _SEPARATION_DISCLAIMER],
    )
