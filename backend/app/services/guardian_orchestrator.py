"""Lightweight Deterministic StateGraph Orchestrator for Innovation 2: Agentic AI Pre-Bill Guardian.

Orchestrates five specialist agents over a NetworkX-traced execution DAG:
1. Clinical Evidence Agent
2. Billing Validation Agent
3. Insurance Analysis Agent
4. Financial Impact Agent (confirmed vs potential vs unverified without double-counting)
5. Documentation Agent (Draft packet only — mandatory human approval gate)

Strict safeguards:
- No external LLM APIs or LangGraph dependencies.
- Never stores raw policy numbers or patient personal identifiers.
- Never automatically approves disputes, rejects claims, rejects payments, or contacts hospitals.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
import time
from uuid import uuid4

import networkx as nx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_session_factory, init_db
from app.models.audit import AuditedBill
from app.models.evidence import AuditedBillLineItem, ClinicalEvidenceDocument
from app.models.guardian import GuardianAgentResult, GuardianReview, GuardianSession
from app.schemas.audit import (
    AuditBillHeaderInputSchema,
    AuditFindingSchema,
    AuditLineItemInputSchema,
    AuditRunRequestSchema,
    AuditRunResponseSchema,
)
from app.schemas.dispute import (
    DisputeBillHeaderSchema,
    DisputeCoverageItemInputSchema,
    DisputeFindingInputSchema,
    DisputeGenerateRequestSchema,
    DisputeInsuranceContextSchema,
    DisputeLetterRecordSchema,
)
from app.schemas.evidence import (
    EvidenceAnalyzeRequestSchema,
    EvidenceResultsResponseSchema,
)
from app.schemas.guardian import (
    FinancialBucketItemSchema,
    FinancialImpactBreakdownSchema,
    GuardianActionItemSchema,
    GuardianAgentResultSchema,
    GuardianAgentResultsResponseSchema,
    GuardianReviewRecordSchema,
    GuardianReviewRequestSchema,
    GuardianSessionResponseSchema,
    GuardianStartRequestSchema,
)
from app.schemas.insurance import (
    InsuranceBillHeaderSchema,
    InsuranceBillLineItemSchema,
    InsuranceCheckRequestSchema,
    InsuranceCheckResponseSchema,
)
from app.services.audit_service import format_inr, run_bill_audit
from app.services.clinical_extractor import sanitize_clinical_line
from app.services.dispute_service import generate_dispute_letter
from app.services.evidence_graph_service import (
    analyze_evidence_for_bill,
    get_evidence_results,
)
from app.services.history_service import get_audit_history_detail
from app.services.insurance_service import run_insurance_coverage_check, validate_policy

_SAFETY_NOTICE = (
    "Pre-Bill Guardian provides decision-support analysis in INR (₹) using deterministic agents. "
    "Human approval is mandatory: no dispute letter is auto-approved, no insurance claim or payment is automatically rejected, "
    "and no external communication is sent to any hospital or insurer."
)

_AGENT_SEQUENCE: tuple[tuple[str, str], ...] = (
    ("clinical_evidence", "Clinical Evidence Agent"),
    ("billing_validation", "Billing Validation Agent"),
    ("insurance_analysis", "Insurance Analysis Agent"),
    ("financial_impact", "Financial Impact Agent"),
    ("documentation", "Documentation Agent"),
)


def _to_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _sanitize_note(note: str | None) -> str | None:
    if not note:
        return None
    cleaned = sanitize_clinical_line(note)
    return cleaned[:1000] if cleaned else None


@dataclass
class GuardianState:
    """Typed StateGraph workflow state passed deterministically across all five agents."""

    session_id: str
    bill_ref: str
    audited_bill: AuditedBill | None = None
    header: AuditBillHeaderInputSchema = field(default_factory=AuditBillHeaderInputSchema)
    line_items: list[AuditLineItemInputSchema] = field(default_factory=list)
    document_ids: list[str] | None = None
    request: GuardianStartRequestSchema | None = None

    # Agent outputs populated sequentially along the StateGraph
    clinical_results: EvidenceResultsResponseSchema | None = None
    audit_response: AuditRunResponseSchema | None = None
    audit_findings: list[AuditFindingSchema] = field(default_factory=list)
    insurance_response: InsuranceCheckResponseSchema | None = None
    financial_breakdown: FinancialImpactBreakdownSchema | None = None
    dispute_draft: DisputeLetterRecordSchema | None = None

    action_checklist: list[GuardianActionItemSchema] = field(default_factory=list)
    agent_records: list[GuardianAgentResultSchema] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _resolve_initial_state(request: GuardianStartRequestSchema, session: Session) -> GuardianState:
    """Resolve existing audited bill context or synthetic/reviewed bill line items."""
    raw_ref = (request.audit_id or request.bill_id or "").strip()
    audited_bill: AuditedBill | None = None

    if raw_ref:
        audited_bill = session.scalar(
            select(AuditedBill)
            .options(selectinload(AuditedBill.findings))
            .where(AuditedBill.audit_id == raw_ref)
        )

    bill_ref = audited_bill.audit_id if audited_bill else (raw_ref or f"GRD-BILL-{uuid4().hex[:8].upper()}")

    header = request.header or AuditBillHeaderInputSchema()
    if audited_bill is not None and request.header is None:
        header = AuditBillHeaderInputSchema(
            hospital_name=audited_bill.hospital_name,
            bill_number=audited_bill.bill_number,
            bill_date=audited_bill.bill_date,
            total_amount=audited_bill.total_bill_amount,
        )

    line_items = list(request.line_items or [])
    if not line_items and audited_bill is not None:
        stored_rows = session.scalars(
            select(AuditedBillLineItem)
            .where(AuditedBillLineItem.audited_bill_id == audited_bill.id)
            .order_by(AuditedBillLineItem.row_number)
        ).all()
        line_items = [
            AuditLineItemInputSchema(
                item_id=row.item_id,
                service_name=row.service_name,
                quantity=row.quantity,
                unit_price=row.unit_price,
                total_amount=row.total_amount,
            )
            for row in stored_rows
        ]
        # Fallback for pre-0002 audits storing findings only
        if not line_items and audited_bill.findings:
            seen_ids: set[str] = set()
            for f in audited_bill.findings:
                if f.item_id in seen_ids:
                    continue
                seen_ids.add(f.item_id)
                line_items.append(
                    AuditLineItemInputSchema(
                        item_id=f.item_id,
                        service_name=f.service_name,
                        quantity=None,
                        unit_price=None,
                        total_amount=f.original_amount,
                    )
                )

    if not line_items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide hospital bill line_items or an existing audit_id with stored line items.",
        )

    return GuardianState(
        session_id=f"GRD-{uuid4().hex[:8].upper()}",
        bill_ref=bill_ref,
        audited_bill=audited_bill,
        header=header,
        line_items=line_items,
        document_ids=request.document_ids,
        request=request,
    )


def _run_clinical_evidence_agent(state: GuardianState, session: Session) -> GuardianAgentResultSchema:
    t0 = time.perf_counter()
    warnings: list[str] = []
    highlights: list[str] = []

    doc_stmt = select(ClinicalEvidenceDocument).where(ClinicalEvidenceDocument.bill_reference == state.bill_ref)
    if state.document_ids:
        doc_stmt = select(ClinicalEvidenceDocument).where(
            (ClinicalEvidenceDocument.bill_reference == state.bill_ref)
            | (ClinicalEvidenceDocument.document_id.in_(state.document_ids))
        )
    docs = list(session.scalars(doc_stmt).all())

    if docs:
        ev_res = analyze_evidence_for_bill(
            EvidenceAnalyzeRequestSchema(
                bill_id=state.bill_ref,
                document_ids=state.document_ids,
                header=state.header,
                line_items=state.line_items,
                findings=state.audit_findings or None,
            ),
            db=session,
        )
        state.clinical_results = ev_res
        s = ev_res.summary
        highlights = [
            f"Documents Analyzed: {len(ev_res.documents)}",
            f"Evidence Matched: {s.evidence_matched_count}",
            f"Conflicting Information: {s.conflicting_information_count}",
            f"Supporting Evidence Missing: {s.supporting_evidence_missing_count}",
            f"Needs Human Review: {s.needs_human_review_count}",
        ]
        if s.conflicting_information_count > 0:
            warnings.append(
                f"{s.conflicting_information_count} item(s) show clinical evidence conflicts requiring human verification."
            )
        for alert in ev_res.missing_document_alerts:
            warnings.append(alert.message)

        status_out = "warning" if (s.conflicting_information_count > 0 or s.needs_human_review_count > 0) else "completed"
        summary_text = (
            f"Matched {len(ev_res.documents)} supporting clinical document(s) against {s.total_bill_items} bill item(s): "
            f"{s.evidence_matched_count} matched, {s.conflicting_information_count} conflicting, "
            f"{s.supporting_evidence_missing_count} missing support, {s.needs_human_review_count} needing human review."
        )
        output_payload = {
            "documents_count": len(ev_res.documents),
            "graph_nodes": ev_res.graph.metrics.total_nodes,
            "graph_edges": ev_res.graph.metrics.total_edges,
            "summary": s.model_dump(),
        }
    else:
        # Check if prior results existed; otherwise record non-accusatory advisory state
        try:
            existing = get_evidence_results(state.bill_ref, db=session)
            state.clinical_results = existing
            s = existing.summary
            status_out = "warning"
            summary_text = f"Loaded existing clinical evidence assessment ({s.total_bill_items} items)."
            highlights = [f"Evidence Matched: {s.evidence_matched_count}", f"Conflicting Information: {s.conflicting_information_count}"]
            output_payload = {"documents_count": len(existing.documents), "summary": s.model_dump()}
        except HTTPException:
            status_out = "warning"
            summary_text = (
                "No supporting clinical documents (prescriptions, lab reports, discharge summaries, or procedure records) "
                "were uploaded for this bill. Missing documentation never proves a service was not performed or medically unnecessary."
            )
            warnings.append(summary_text)
            highlights = ["Documents Uploaded: 0", "All bill items remain clinically unverified until supporting records are attached."]
            output_payload = {"documents_count": 0, "summary": None}

    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    state.warnings.extend(warnings)
    return GuardianAgentResultSchema(
        execution_order=1,
        agent_key="clinical_evidence",
        agent_name="Clinical Evidence Agent",
        status=status_out,  # type: ignore[arg-type]
        duration_ms=elapsed,
        summary=summary_text,
        highlights=highlights,
        warnings=warnings,
        output_payload=output_payload,
        created_at=datetime.now(timezone.utc),
    )


def _run_billing_validation_agent(state: GuardianState, session: Session) -> GuardianAgentResultSchema:
    t0 = time.perf_counter()
    warnings: list[str] = []

    if state.audited_bill is not None:
        detail = get_audit_history_detail(state.audited_bill.audit_id, db=session)
        state.audit_findings = list(detail.findings)
        summary = detail
        confirmed_cnt = detail.confirmed_findings_count
        needs_rev_cnt = detail.needs_review_findings_count
        dismissed_cnt = detail.dismissed_findings_count
        potential_disp = detail.potential_disputed_amount
        confirmed_disp = detail.confirmed_disputed_amount
        total_findings = detail.flagged_findings_count
        audit_id = detail.audit_id
        reused_existing = True
    else:
        audit_res = run_bill_audit(
            AuditRunRequestSchema(header=state.header, line_items=state.line_items),
            db=session,
        )
        state.audit_response = audit_res
        state.audit_findings = list(audit_res.findings)
        if audit_res.audit_id:
            state.audited_bill = session.scalar(
                select(AuditedBill).where(AuditedBill.audit_id == audit_res.audit_id)
            )
            state.bill_ref = audit_res.audit_id
        s = audit_res.summary
        confirmed_cnt = s.confirmed_count
        needs_rev_cnt = s.needs_review_count
        dismissed_cnt = s.dismissed_count
        potential_disp = s.potential_disputed_amount
        confirmed_disp = s.confirmed_disputed_amount
        total_findings = s.total_findings
        audit_id = audit_res.audit_id
        reused_existing = False

    highlights = [
        f"Audit Record: {audit_id or 'In-Session'} ({'Reused Existing' if reused_existing else 'New Audit Run'})",
        f"Line Items Audited: {len(state.line_items)}",
        f"Flagged Findings: {total_findings} (Confirmed: {confirmed_cnt}, Needs Review: {needs_rev_cnt}, Dismissed: {dismissed_cnt})",
        f"Billing Flag Potential Variance: {format_inr(potential_disp)}",
    ]

    if needs_rev_cnt > 0:
        warnings.append(f"{needs_rev_cnt} billing audit finding(s) await human confirmation or dismissal.")

    status_out = "warning" if (needs_rev_cnt > 0 or confirmed_cnt > 0) else "completed"
    summary_text = (
        f"Evaluated {len(state.line_items)} billed item(s) under INR audit rules ({audit_id}): "
        f"{total_findings} finding(s) flagged ({confirmed_cnt} confirmed, {needs_rev_cnt} needs review)."
    )

    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    state.warnings.extend(warnings)
    return GuardianAgentResultSchema(
        execution_order=2,
        agent_key="billing_validation",
        agent_name="Billing Validation Agent",
        status=status_out,  # type: ignore[arg-type]
        duration_ms=elapsed,
        summary=summary_text,
        highlights=highlights,
        warnings=warnings,
        output_payload={
            "audit_id": audit_id,
            "reused_existing_audit": reused_existing,
            "total_findings": total_findings,
            "confirmed_count": confirmed_cnt,
            "needs_review_count": needs_rev_cnt,
            "dismissed_count": dismissed_cnt,
            "potential_disputed_amount": round(potential_disp, 2),
            "confirmed_disputed_amount": round(confirmed_disp, 2),
        },
        created_at=datetime.now(timezone.utc),
    )


def _run_insurance_analysis_agent(state: GuardianState, session: Session) -> GuardianAgentResultSchema:
    t0 = time.perf_counter()
    warnings: list[str] = []
    policy = state.request.policy if state.request else None

    if policy is None:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        msg = "No insurance policy parameters provided; skipped policy coverage estimation without fabricating insurer rules."
        return GuardianAgentResultSchema(
            execution_order=3,
            agent_key="insurance_analysis",
            agent_name="Insurance Analysis Agent",
            status="skipped",
            duration_ms=elapsed,
            summary=msg,
            highlights=["Coverage Evaluation: Skipped (no policy entered)"],
            warnings=[],
            output_payload={"evaluated": False, "evaluation_id": None},
            created_at=datetime.now(timezone.utc),
        )

    validation = validate_policy(policy)
    ins_res = run_insurance_coverage_check(
        InsuranceCheckRequestSchema(
            audit_id=state.audited_bill.audit_id if state.audited_bill else None,
            policy=policy,
            header=InsuranceBillHeaderSchema(
                hospital_name=state.header.hospital_name,
                bill_number=state.header.bill_number,
                bill_date=state.header.bill_date,
                total_amount=state.header.total_amount,
            ),
            line_items=[
                InsuranceBillLineItemSchema(
                    item_id=it.item_id,
                    service_name=it.service_name,
                    quantity=it.quantity,
                    unit_price=it.unit_price,
                    total_amount=it.total_amount,
                )
                for it in state.line_items
            ],
        ),
        db=session,
    )
    state.insurance_response = ins_res
    s = ins_res.summary

    highlights = [
        f"Coverage Evaluation: {ins_res.evaluation_id or 'In-Memory'}",
        f"Overall Status: {s.coverage_status}",
        f"Estimated Covered: {format_inr(s.estimated_covered_amount)}",
        f"Estimated Non-Covered: {format_inr(s.estimated_non_covered_amount)}",
        f"Estimated Patient Payable: {format_inr(s.patient_payable_amount)}",
    ]

    if not validation.is_complete:
        warnings.append(f"Policy details incomplete ({', '.join(validation.missing_fields)}); some items require manual verification.")
    if s.estimated_non_covered_amount > 0:
        warnings.append(f"Estimated non-covered exclusions total {format_inr(s.estimated_non_covered_amount)}.")

    status_out = "warning" if (not validation.is_complete or s.estimated_non_covered_amount > 0) else "completed"
    summary_text = (
        f"Estimated pre-payment coverage in INR ({s.coverage_status}): "
        f"{format_inr(s.estimated_covered_amount)} covered, {format_inr(s.estimated_non_covered_amount)} non-covered, "
        f"{format_inr(s.patient_payable_amount)} patient payable (using illustrative policy rules)."
    )

    # Privacy: never persist raw policy_number in Guardian payload
    safe_payload = {
        "evaluated": True,
        "evaluation_id": ins_res.evaluation_id,
        "provider_category": sanitize_clinical_line(policy.provider_name or "") if policy.provider_name else None,
        "network_status": policy.network_status,
        "policy_complete": ins_res.policy_complete,
        "coverage_status": s.coverage_status,
        "estimated_covered_amount": s.estimated_covered_amount,
        "estimated_non_covered_amount": s.estimated_non_covered_amount,
        "patient_payable_amount": s.patient_payable_amount,
        "remaining_insurance_balance": s.remaining_insurance_balance,
    }

    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    state.warnings.extend(warnings)
    return GuardianAgentResultSchema(
        execution_order=3,
        agent_key="insurance_analysis",
        agent_name="Insurance Analysis Agent",
        status=status_out,  # type: ignore[arg-type]
        duration_ms=elapsed,
        summary=summary_text,
        highlights=highlights,
        warnings=warnings,
        output_payload=safe_payload,
        created_at=datetime.now(timezone.utc),
    )


def _resolve_line_item_amount(item: AuditLineItemInputSchema) -> float:
    if item.total_amount is not None:
        return round(float(item.total_amount), 2)
    qty = float(item.quantity) if item.quantity is not None else 1.0
    if item.unit_price is not None:
        return round(qty * float(item.unit_price), 2)
    return 0.0


def _compute_clinical_conflict_amount(item_amount: float, item: AuditLineItemInputSchema, ev_item) -> float:
    """Estimate proportional conflict exposure for quantity mismatches without fabricating amounts."""
    if item_amount <= 0:
        return 0.0
    for src in (ev_item.matched_sources or []):
        if src.match_type == "conflict":
            # Cancelled/not performed -> full billed line item is in conflict
            if src.conflict_reason and "notes:" in src.conflict_reason:
                return item_amount
            if (
                item.quantity is not None
                and item.quantity > 0
                and src.extracted_quantity is not None
                and item.quantity > src.extracted_quantity
            ):
                diff_ratio = (float(item.quantity) - float(src.extracted_quantity)) / float(item.quantity)
                return round(item_amount * min(1.0, max(0.0, diff_ratio)), 2)
    return item_amount


def _run_financial_impact_agent(state: GuardianState, _session: Session) -> GuardianAgentResultSchema:
    """Strictly separate confirmed, potential, and unverified financial amounts per item without double-counting."""
    t0 = time.perf_counter()

    findings_by_item: dict[str, list[AuditFindingSchema]] = defaultdict(list)
    for f in state.audit_findings:
        findings_by_item[f.item_id].append(f)

    evidence_by_item = {}
    if state.clinical_results:
        for r in state.clinical_results.results:
            evidence_by_item[r.item_id] = r

    insurance_by_item = {}
    if state.insurance_response:
        for row in state.insurance_response.breakdown:
            insurance_by_item[row.item_id] = row

    line_sum = round(sum(_resolve_line_item_amount(it) for it in state.line_items), 2)
    total_billed = (
        round(float(state.header.total_amount), 2)
        if state.header.total_amount is not None and state.header.total_amount > 0
        else line_sum
    )

    confirmed_total = 0.0
    potential_total = 0.0
    unverified_total = 0.0

    confirmed_items: list[FinancialBucketItemSchema] = []
    potential_items: list[FinancialBucketItemSchema] = []
    unverified_items: list[FinancialBucketItemSchema] = []

    for item in state.line_items:
        billed = _resolve_line_item_amount(item)
        if billed <= 0:
            continue

        remaining = billed
        item_findings = findings_by_item.get(item.item_id, [])
        ev_item = evidence_by_item.get(item.item_id)
        ins_row = insurance_by_item.get(item.item_id)

        # 1. CONFIRMED FINANCIAL AMOUNTS (only human-confirmed billing or evidence discrepancies)
        confirmed_amt = 0.0
        confirmed_reasons: list[str] = []
        confirmed_agents: list[str] = []

        confirmed_finding_sum = sum(
            f.potential_disputed_amount for f in item_findings if f.reviewer_status == "confirmed"
        )
        if confirmed_finding_sum > 0:
            take = min(remaining, round(confirmed_finding_sum, 2))
            confirmed_amt = round(confirmed_amt + take, 2)
            remaining = round(remaining - take, 2)
            confirmed_reasons.append("Reviewer-confirmed billing audit discrepancy")
            confirmed_agents.append("Billing Validation Agent")

        if ev_item and ev_item.classification == "Conflicting Information" and ev_item.reviewer_decision == "confirmed":
            ev_conflict_amt = _compute_clinical_conflict_amount(billed, item, ev_item)
            take = min(remaining, ev_conflict_amt)
            if take > 0:
                confirmed_amt = round(confirmed_amt + take, 2)
                remaining = round(remaining - take, 2)
                confirmed_reasons.append("Reviewer-confirmed clinical evidence conflict")
                confirmed_agents.append("Clinical Evidence Agent")

        if confirmed_amt > 0:
            confirmed_total = round(confirmed_total + confirmed_amt, 2)
            confirmed_items.append(
                FinancialBucketItemSchema(
                    item_id=item.item_id,
                    service_name=item.service_name,
                    billed_amount=billed,
                    attributed_amount=confirmed_amt,
                    bucket="confirmed",
                    source_reason="; ".join(confirmed_reasons),
                    source_agents=confirmed_agents,
                )
            )

        # 2. POTENTIAL FINANCIAL IMPACT (unconfirmed deterministic discrepancies, clinical conflicts, verified-rule variances, or policy exclusions)
        potential_amt = 0.0
        potential_reasons: list[str] = []
        potential_agents: list[str] = []

        if remaining > 0:
            det_or_verified_sum = sum(
                f.potential_disputed_amount
                for f in item_findings
                if f.reviewer_status == "needs_review"
                and f.rule_verification_status in {"deterministic_check", "verified"}
            )
            if det_or_verified_sum > 0:
                take = min(remaining, round(det_or_verified_sum, 2))
                potential_amt = round(potential_amt + take, 2)
                remaining = round(remaining - take, 2)
                potential_reasons.append("Unconfirmed deterministic/verified billing variance")
                potential_agents.append("Billing Validation Agent")

        if remaining > 0 and ev_item and ev_item.classification == "Conflicting Information" and ev_item.reviewer_decision == "pending":
            ev_conflict_amt = _compute_clinical_conflict_amount(billed, item, ev_item)
            # Deduplicate against any confirmed/deterministic billing conflict already attributed
            take = min(remaining, max(0.0, round(ev_conflict_amt - potential_amt - confirmed_amt, 2)))
            if take > 0:
                potential_amt = round(potential_amt + take, 2)
                remaining = round(remaining - take, 2)
                potential_reasons.append("Clinical evidence conflict (quantity or status mismatch)")
                potential_agents.append("Clinical Evidence Agent")

        if remaining > 0 and ins_row and ins_row.coverage_status == "Not Covered":
            non_cov_portion = round(max(0.0, ins_row.billed_amount - ins_row.eligible_amount), 2)
            take = min(remaining, non_cov_portion)
            if take > 0:
                potential_amt = round(potential_amt + take, 2)
                remaining = round(remaining - take, 2)
                potential_reasons.append("Estimated non-covered policy exclusion")
                potential_agents.append("Insurance Analysis Agent")

        if potential_amt > 0:
            potential_total = round(potential_total + potential_amt, 2)
            potential_items.append(
                FinancialBucketItemSchema(
                    item_id=item.item_id,
                    service_name=item.service_name,
                    billed_amount=billed,
                    attributed_amount=potential_amt,
                    bucket="potential",
                    source_reason="; ".join(potential_reasons),
                    source_agents=list(dict.fromkeys(potential_agents)),
                )
            )

        # 3. UNVERIFIED AMOUNTS (illustrative-rule variances, missing clinical docs, manual-verification insurance)
        unverified_amt = 0.0
        unverified_reasons: list[str] = []
        unverified_agents: list[str] = []

        if remaining > 0:
            illustrative_sum = sum(
                f.potential_disputed_amount
                for f in item_findings
                if f.reviewer_status == "needs_review" and f.rule_verification_status == "illustrative_sample"
            )
            if illustrative_sum > 0:
                take = min(remaining, round(illustrative_sum, 2))
                unverified_amt = round(unverified_amt + take, 2)
                remaining = round(remaining - take, 2)
                unverified_reasons.append("Illustrative unverified market/tariff benchmark variance")
                unverified_agents.append("Billing Validation Agent")

        if remaining > 0 and ev_item and ev_item.classification in {"Supporting Evidence Missing", "Needs Human Review"}:
            if ev_item.reviewer_decision in {"pending", "additional_evidence_requested"}:
                take = remaining
                unverified_amt = round(unverified_amt + take, 2)
                remaining = 0.0
                unverified_reasons.append(f"Clinical evidence '{ev_item.classification}'")
                unverified_agents.append("Clinical Evidence Agent")

        if remaining > 0 and ins_row and ins_row.coverage_status == "Requires Manual Verification":
            take = remaining
            unverified_amt = round(unverified_amt + take, 2)
            remaining = 0.0
            unverified_reasons.append("Insurance coverage requires manual verification")
            unverified_agents.append("Insurance Analysis Agent")

        if unverified_amt > 0:
            unverified_total = round(unverified_total + unverified_amt, 2)
            unverified_items.append(
                FinancialBucketItemSchema(
                    item_id=item.item_id,
                    service_name=item.service_name,
                    billed_amount=billed,
                    attributed_amount=unverified_amt,
                    bucket="unverified",
                    source_reason="; ".join(unverified_reasons),
                    source_agents=list(dict.fromkeys(unverified_agents)),
                )
            )

    verified_baseline = round(max(0.0, total_billed - confirmed_total - potential_total - unverified_total), 2)

    breakdown = FinancialImpactBreakdownSchema(
        currency="INR",
        currency_symbol="₹",
        total_billed_amount=total_billed,
        confirmed_financial_amounts=confirmed_total,
        potential_financial_impact=potential_total,
        unverified_amounts=unverified_total,
        verified_baseline_amount=verified_baseline,
        confirmed_items=confirmed_items,
        potential_items=potential_items,
        unverified_items=unverified_items,
        double_counting_prevented=True,
        methodology_note=(
            "Each hospital bill line item is partitioned strictly once across Confirmed, Potential, "
            "Unverified, and Verified Baseline buckets (Confirmed + Potential + Unverified <= item billed amount) "
            "so overlapping billing flags, clinical conflicts, and insurance notes are never double-counted or fabricated."
        ),
    )
    state.financial_breakdown = breakdown

    highlights = [
        f"Total Billed: {format_inr(total_billed)}",
        f"Confirmed Financial Amounts: {format_inr(confirmed_total)} ({len(confirmed_items)} item(s))",
        f"Potential Financial Impact: {format_inr(potential_total)} ({len(potential_items)} item(s))",
        f"Unverified Amounts: {format_inr(unverified_total)} ({len(unverified_items)} item(s))",
        f"Verified Baseline: {format_inr(verified_baseline)}",
    ]

    summary_text = (
        f"Separated {format_inr(total_billed)} total bill into {format_inr(confirmed_total)} confirmed, "
        f"{format_inr(potential_total)} potential impact, and {format_inr(unverified_total)} unverified exposure without double-counting."
    )

    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    return GuardianAgentResultSchema(
        execution_order=4,
        agent_key="financial_impact",
        agent_name="Financial Impact Agent",
        status="completed",
        duration_ms=elapsed,
        summary=summary_text,
        highlights=highlights,
        warnings=[],
        output_payload=breakdown.model_dump(),
        created_at=datetime.now(timezone.utc),
    )


def _run_documentation_agent(state: GuardianState, session: Session) -> GuardianAgentResultSchema:
    """Build actionable Pre-Payment Checklist & optional Draft dispute packet (never auto-approved)."""
    t0 = time.perf_counter()
    checklist: list[GuardianActionItemSchema] = []
    warnings: list[str] = []

    # 1. Clinical conflicts & missing documentation actions
    if state.clinical_results:
        for ev in state.clinical_results.results:
            if ev.classification == "Conflicting Information":
                checklist.append(
                    GuardianActionItemSchema(
                        action_id=f"ACT-CLN-{ev.item_id}",
                        priority="high",
                        source_agent="Clinical Evidence Agent",
                        title=f"Verify clinical conflict: {ev.service_name}",
                        description=ev.explanation,
                        amount_inr=ev.billed_total_amount,
                        requires_human_decision=True,
                    )
                )
            elif ev.classification in {"Supporting Evidence Missing", "Needs Human Review"}:
                checklist.append(
                    GuardianActionItemSchema(
                        action_id=f"ACT-DOC-{ev.item_id}",
                        priority="medium",
                        source_agent="Clinical Evidence Agent",
                        title=f"Obtain or verify documentation: {ev.service_name}",
                        description=ev.explanation,
                        amount_inr=ev.billed_total_amount,
                        requires_human_decision=True,
                    )
                )

    # 2. Billing validation findings
    for f in state.audit_findings:
        if f.reviewer_status != "dismissed":
            checklist.append(
                GuardianActionItemSchema(
                    action_id=f"ACT-AUD-{f.finding_id}",
                    priority="high" if f.severity == "high" else "medium",
                    source_agent="Billing Validation Agent",
                    title=f"Review billing flag ({f.issue_category.replace('_', ' ')}): {f.service_name}",
                    description=f.explanation,
                    amount_inr=f.potential_disputed_amount,
                    requires_human_decision=True,
                )
            )

    # 3. Insurance non-covered / manual verification items
    if state.insurance_response:
        for row in state.insurance_response.breakdown:
            if row.coverage_status in {"Not Covered", "Requires Manual Verification"}:
                checklist.append(
                    GuardianActionItemSchema(
                        action_id=f"ACT-INS-{row.item_id}",
                        priority="medium",
                        source_agent="Insurance Analysis Agent",
                        title=f"Confirm policy coverage ({row.coverage_status}): {row.service_name}",
                        description=row.explanation,
                        amount_inr=row.billed_amount,
                        requires_human_decision=True,
                    )
                )

    # Generate Draft dispute letter strictly as editable Draft (no patient PII, never auto-approved)
    dispute_id: str | None = None
    should_draft = bool(state.request and state.request.generate_dispute_draft and (state.audit_findings or checklist))
    if should_draft:
        ins_ctx = None
        if state.insurance_response:
            s = state.insurance_response.summary
            ins_ctx = DisputeInsuranceContextSchema(
                coverage_status=s.coverage_status,
                total_hospital_bill=s.total_hospital_bill,
                estimated_covered_amount=s.estimated_covered_amount,
                estimated_non_covered_amount=s.estimated_non_covered_amount,
                patient_payable_amount=s.patient_payable_amount,
                policy_complete=state.insurance_response.policy_complete,
                breakdown=[
                    DisputeCoverageItemInputSchema(
                        item_id=b.item_id,
                        service_name=b.service_name,
                        billed_amount=b.billed_amount,
                        coverage_status=b.coverage_status,
                        eligible_amount=b.eligible_amount,
                        patient_payable=b.patient_payable,
                        explanation=b.explanation,
                    )
                    for b in state.insurance_response.breakdown
                ],
            )

        finding_inputs = [
            DisputeFindingInputSchema(
                finding_id=f.finding_id,
                item_id=f.item_id,
                row_numbers=list(f.row_numbers),
                service_name=f.service_name,
                issue_category=f.issue_category,
                severity=f.severity,
                explanation=f.explanation,
                original_amount=f.original_amount,
                potential_disputed_amount=f.potential_disputed_amount,
                rule_verification_status=f.rule_verification_status,
                rule_source_label=f.rule_source_label,
                reviewer_status=f.reviewer_status,
            )
            for f in state.audit_findings
        ]

        draft = generate_dispute_letter(
            DisputeGenerateRequestSchema(
                audit_id=state.audited_bill.audit_id if state.audited_bill else None,
                header=DisputeBillHeaderSchema(
                    hospital_name=state.header.hospital_name,
                    bill_number=state.header.bill_number,
                    bill_date=state.header.bill_date,
                    total_amount=state.header.total_amount,
                ),
                patient=None,  # Strict privacy: never inject or fabricate patient PII in automated Guardian draft
                findings=finding_inputs,
                insurance=ins_ctx,
                include_needs_review=True,
            ),
            db=session,
        )
        state.dispute_draft = draft
        dispute_id = draft.dispute_id

    state.action_checklist = checklist
    highlights = [
        f"Checklist Action Items: {len(checklist)}",
        f"Dispute Packet: {dispute_id + ' (Draft — Requires Human Approval)' if dispute_id else 'Not Generated'}",
        "External Communication: Disabled (human approval mandatory)",
    ]
    warnings.append("Mandatory Human Approval Gate active: review checklist and explicitly approve before acting.")

    summary_text = (
        f"Prepared {len(checklist)} pre-payment review action item(s)"
        + (f" and Draft dispute packet '{dispute_id}'." if dispute_id else ".")
        + " Awaiting mandatory human review sign-off."
    )

    elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
    state.warnings.extend(warnings)
    return GuardianAgentResultSchema(
        execution_order=5,
        agent_key="documentation",
        agent_name="Documentation Agent",
        status="awaiting_human_review",
        duration_ms=elapsed,
        summary=summary_text,
        highlights=highlights,
        warnings=warnings,
        output_payload={
            "checklist_count": len(checklist),
            "dispute_draft_id": dispute_id,
            "dispute_status": "Draft" if dispute_id else None,
            "auto_approved": False,
        },
        created_at=datetime.now(timezone.utc),
    )


def _build_execution_dag(records: list[GuardianAgentResultSchema]) -> dict:
    """Construct NetworkX execution DAG metadata showing exact StateGraph flow."""
    dag = nx.DiGraph()
    for order, (key, label) in enumerate(_AGENT_SEQUENCE, start=1):
        rec = next((r for r in records if r.agent_key == key), None)
        dag.add_node(
            key,
            order=order,
            label=label,
            status=rec.status if rec else "pending",
            duration_ms=rec.duration_ms if rec else 0.0,
        )
    dag.add_node("human_review_gate", order=6, label="Mandatory Human Approval Gate", status="awaiting_human_review")

    for i in range(len(_AGENT_SEQUENCE) - 1):
        dag.add_edge(_AGENT_SEQUENCE[i][0], _AGENT_SEQUENCE[i + 1][0], transition="state_handoff")
    dag.add_edge(_AGENT_SEQUENCE[-1][0], "human_review_gate", transition="requires_human_approval")

    return {
        "orchestrator": "deterministic_state_graph",
        "is_dag": nx.is_directed_acyclic_graph(dag),
        "nodes": [{"id": nid, **attrs} for nid, attrs in dag.nodes(data=True)],
        "edges": [{"source": u, "target": v, **attrs} for u, v, attrs in dag.edges(data=True)],
    }


def _session_to_response(
    row: GuardianSession,
    agent_rows: list[GuardianAgentResult],
    review_rows: list[GuardianReview],
) -> GuardianSessionResponseSchema:
    breakdown = FinancialImpactBreakdownSchema(**row.financial_breakdown_json)
    agents_out = [
        GuardianAgentResultSchema(
            execution_order=a.execution_order,
            agent_key=a.agent_key,  # type: ignore[arg-type]
            agent_name=a.agent_name,
            status=a.status,  # type: ignore[arg-type]
            duration_ms=a.duration_ms,
            summary=a.summary,
            highlights=list(a.highlights_json or []),
            warnings=list(a.warnings_json or []),
            output_payload=dict(a.output_payload_json or {}),
            created_at=_to_utc(a.created_at),
        )
        for a in sorted(agent_rows, key=lambda x: x.execution_order)
    ]
    reviews_out = [
        GuardianReviewRecordSchema(
            review_id=r.review_id,
            decision=r.decision,  # type: ignore[arg-type]
            reviewer_role=r.reviewer_role,
            reviewer_note=r.reviewer_note,
            approved_action_ids=list(r.approved_action_ids_json or []),
            decided_at=_to_utc(r.decided_at),
        )
        for r in sorted(review_rows, key=lambda x: x.decided_at, reverse=True)
    ]

    return GuardianSessionResponseSchema(
        session_id=row.session_id,
        bill_id=row.bill_reference,
        orchestrator_engine="deterministic_state_graph",
        session_status=row.session_status,  # type: ignore[arg-type]
        readiness_status=row.readiness_status,
        human_approval_required=row.human_approval_required,
        human_approved=row.human_approved,
        safety_notice=_SAFETY_NOTICE,
        currency=row.currency,
        currency_symbol="₹",
        financial_impact=breakdown,
        linked_audit_id=row.linked_audit_id,
        linked_evaluation_id=row.linked_evaluation_id,
        linked_dispute_id=row.linked_dispute_id,
        execution_dag=dict(row.execution_dag_json or {}),
        action_checklist=[GuardianActionItemSchema(**a) for a in (row.action_checklist_json or [])],
        warnings=list(row.warnings_json or []),
        reviews=reviews_out,
        agent_results=agents_out,
        created_at=_to_utc(row.created_at),
        updated_at=_to_utc(row.updated_at),
    )


def start_guardian_session(
    request: GuardianStartRequestSchema,
    db: Session | None = None,
) -> GuardianSessionResponseSchema:
    """Execute the deterministic 5-agent StateGraph workflow and persist results for human review."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        state = _resolve_initial_state(request, session)

        # Deterministic StateGraph pipeline execution (5 agents in defined order)
        r1 = _run_clinical_evidence_agent(state, session)
        r2 = _run_billing_validation_agent(state, session)
        r3 = _run_insurance_analysis_agent(state, session)
        r4 = _run_financial_impact_agent(state, session)
        r5 = _run_documentation_agent(state, session)

        state.agent_records = [r1, r2, r3, r4, r5]
        dag_meta = _build_execution_dag(state.agent_records)

        breakdown = state.financial_breakdown
        assert breakdown is not None

        if breakdown.confirmed_financial_amounts > 0 or breakdown.potential_financial_impact > 0:
            readiness = "hold_for_clarification"
        elif breakdown.unverified_amounts > 0 or state.action_checklist:
            readiness = "review_recommended"
        else:
            readiness = "ready_for_human_clearance"

        dedup_warnings = list(dict.fromkeys(state.warnings))
        linked_audit_id = state.audited_bill.audit_id if state.audited_bill else (
            state.audit_response.audit_id if state.audit_response else None
        )
        linked_eval_id = state.insurance_response.evaluation_id if state.insurance_response else None
        linked_dispute_id = state.dispute_draft.dispute_id if state.dispute_draft else None

        session_row = GuardianSession(
            session_id=state.session_id,
            audited_bill_id=state.audited_bill.id if state.audited_bill else None,
            bill_reference=state.bill_ref,
            session_status="awaiting_human_review",
            readiness_status=readiness,
            human_approval_required=True,
            human_approved=False,
            currency="INR",
            total_billed_amount=breakdown.total_billed_amount,
            confirmed_financial_amount=breakdown.confirmed_financial_amounts,
            potential_financial_impact=breakdown.potential_financial_impact,
            unverified_amount=breakdown.unverified_amounts,
            verified_baseline_amount=breakdown.verified_baseline_amount,
            linked_audit_id=linked_audit_id,
            linked_evaluation_id=linked_eval_id,
            linked_dispute_id=linked_dispute_id,
            execution_dag_json=dag_meta,
            financial_breakdown_json=breakdown.model_dump(),
            action_checklist_json=[a.model_dump() for a in state.action_checklist],
            warnings_json=dedup_warnings,
        )
        session.add(session_row)
        session.flush()

        agent_rows: list[GuardianAgentResult] = []
        for rec in state.agent_records:
            a_row = GuardianAgentResult(
                guardian_session_id=session_row.id,
                session_id=state.session_id,
                execution_order=rec.execution_order,
                agent_key=rec.agent_key,
                agent_name=rec.agent_name,
                status=rec.status,
                duration_ms=rec.duration_ms,
                summary=rec.summary,
                highlights_json=rec.highlights,
                warnings_json=rec.warnings,
                output_payload_json=rec.output_payload,
            )
            session.add(a_row)
            agent_rows.append(a_row)

        session.commit()
        session.refresh(session_row)
        for a_row in agent_rows:
            session.refresh(a_row)

        return _session_to_response(session_row, agent_rows, [])
    finally:
        if owns_session:
            session.close()


def _load_session_bundle(
    session_id: str,
    db: Session,
) -> tuple[GuardianSession, list[GuardianAgentResult], list[GuardianReview]]:
    row = session_id_row = db.scalar(
        select(GuardianSession).where(GuardianSession.session_id == session_id.strip())
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Guardian session '{session_id}' was not found.",
        )
    agent_rows = list(
        db.scalars(
            select(GuardianAgentResult)
            .where(GuardianAgentResult.guardian_session_id == session_id_row.id)
            .order_by(GuardianAgentResult.execution_order)
        ).all()
    )
    review_rows = list(
        db.scalars(
            select(GuardianReview)
            .where(GuardianReview.guardian_session_id == session_id_row.id)
            .order_by(GuardianReview.decided_at.desc())
        ).all()
    )
    return row, agent_rows, review_rows


def get_guardian_session(session_id: str, db: Session | None = None) -> GuardianSessionResponseSchema:
    """Retrieve a persisted Guardian session and its full StateGraph breakdown."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        row, agent_rows, review_rows = _load_session_bundle(session_id, session)
        return _session_to_response(row, agent_rows, review_rows)
    finally:
        if owns_session:
            session.close()


def get_guardian_agent_results(
    session_id: str,
    db: Session | None = None,
) -> GuardianAgentResultsResponseSchema:
    """Retrieve ordered outputs from all 5 specialist agents for a Guardian session."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        row, agent_rows, review_rows = _load_session_bundle(session_id, session)
        full = _session_to_response(row, agent_rows, review_rows)
        return GuardianAgentResultsResponseSchema(
            session_id=full.session_id,
            bill_id=full.bill_id,
            session_status=full.session_status,
            orchestrator_engine=full.orchestrator_engine,
            total_agents=len(full.agent_results),
            agent_results=full.agent_results,
        )
    finally:
        if owns_session:
            session.close()


def submit_guardian_review(
    payload: GuardianReviewRequestSchema,
    db: Session | None = None,
) -> GuardianSessionResponseSchema:
    """Record mandatory human approval/decision on a Guardian session without auto-executing external actions."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        row, agent_rows, _ = _load_session_bundle(payload.session_id, session)

        safe_role = sanitize_clinical_line(payload.reviewer_role) or "Billing Reviewer"
        safe_note = _sanitize_note(payload.reviewer_note)

        review_row = GuardianReview(
            review_id=f"GREV-{uuid4().hex[:8].upper()}",
            guardian_session_id=row.id,
            session_id=row.session_id,
            decision=payload.decision,
            reviewer_role=safe_role[:100],
            reviewer_note=safe_note,
            approved_action_ids_json=list(payload.approved_action_ids),
        )
        session.add(review_row)

        if payload.decision == "request_more_evidence":
            row.session_status = "more_evidence_requested"
            row.human_approved = False
        else:
            row.session_status = payload.decision
            row.human_approved = True

        # Update human_review_gate node status in execution DAG metadata
        dag = dict(row.execution_dag_json or {})
        dag_nodes = []
        for node in dag.get("nodes", []):
            updated_node = dict(node)
            if updated_node.get("id") == "human_review_gate":
                updated_node["status"] = row.session_status
            dag_nodes.append(updated_node)
        dag["nodes"] = dag_nodes
        row.execution_dag_json = dag

        session.commit()
        _, agent_rows_refreshed, review_rows_refreshed = _load_session_bundle(row.session_id, session)
        session.refresh(row)
        return _session_to_response(row, agent_rows_refreshed, review_rows_refreshed)
    finally:
        if owns_session:
            session.close()
