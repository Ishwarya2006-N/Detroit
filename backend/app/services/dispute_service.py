"""Structured template-based Hospital Bill Dispute Letter service (Task 8 DB-backed).

Privacy & AI transparency guarantee:
- Uses a deterministic structured template generator (no external LLM API is called).
- Persists dispute drafts and approvals in SQLAlchemy 2.0 (PostgreSQL or SQLite fallback)
  without logging sensitive patient details.
"""

from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_session_factory, init_db
from app.models.audit import AuditedBill
from app.models.dispute import DisputeLetter
from app.schemas.dispute import (
    DisputeApproveRequestSchema,
    DisputedItemDetailSchema,
    DisputeGenerateRequestSchema,
    DisputeLetterRecordSchema,
    DisputeLetterUpdateSchema,
)
from app.services.audit_service import format_inr

_CATEGORY_LABELS = {
    "duplicate_charge": "Possible Duplicate Charge",
    "unusual_price": "Unusual Price / Calculation Variance",
    "excess_quantity": "Quantity Discrepancy",
    "non_covered_item": "Potentially Non-Covered / Excluded Item",
}

_GENERATION_NOTICE = (
    "Generated using a deterministic structured template (no external LLM API configured). "
    "No patient information was transmitted to external AI services."
)

_DISCLAIMER = (
    "This draft is a formal request for billing clarification and pre-payment review. "
    "Unverified findings represent potential discrepancies and do not allege fraud or confirm insurer claim rejection."
)


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _model_to_schema(row: DisputeLetter) -> DisputeLetterRecordSchema:
    return DisputeLetterRecordSchema(
        dispute_id=row.dispute_id,
        status=row.status,  # type: ignore[arg-type]
        currency=row.currency,
        currency_symbol="₹",
        generation_mode=row.generation_mode,  # type: ignore[arg-type]
        generation_notice=_GENERATION_NOTICE,
        disclaimer=_DISCLAIMER,
        letter_date=row.letter_date,
        recipient=row.recipient,
        subject=row.subject,
        letter_body=row.letter_body,
        hospital_name=row.hospital_name,
        bill_number=row.bill_number,
        bill_date=row.bill_date,
        total_bill_amount=round(row.total_bill_amount, 2),
        total_disputed_amount=round(row.total_disputed_amount, 2),
        disputed_items=[DisputedItemDetailSchema(**item) for item in (row.disputed_items_json or [])],
        insurance_notes=list(row.insurance_notes_json or []),
        missing_placeholders=list(row.missing_placeholders_json or []),
        approved_by=row.approved_by,
        approved_at=_to_utc(row.approved_at),
        created_at=_to_utc(row.created_at) or datetime.now(timezone.utc),
        updated_at=_to_utc(row.updated_at) or datetime.now(timezone.utc),
    )


def get_dispute_letter(dispute_id: str, db: Session | None = None) -> DisputeLetterRecordSchema:
    """Retrieve a stored dispute letter draft or approved record from the database."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        row = session.execute(
            select(DisputeLetter).where(DisputeLetter.dispute_id == dispute_id)
        ).scalar_one_or_none()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Dispute letter '{dispute_id}' was not found.",
            )
        return _model_to_schema(row)
    finally:
        if owns_session:
            session.close()


def _build_insurance_notes(request: DisputeGenerateRequestSchema) -> list[str]:
    notes: list[str] = []
    ins = request.insurance
    if not ins:
        return notes

    if ins.coverage_status:
        notes.append(
            f"Pre-payment insurance screening (using illustrative sample rules) indicated an estimated "
            f"coverage status of '{ins.coverage_status}'."
        )
    if ins.estimated_non_covered_amount is not None and ins.estimated_non_covered_amount > 0:
        notes.append(
            f"Estimated non-covered or unverified items total {format_inr(ins.estimated_non_covered_amount)}; "
            "this is a pre-payment estimate and does NOT indicate an official insurer rejection."
        )
    for row in ins.breakdown:
        if row.coverage_status in {"Not Covered", "Requires Manual Verification"}:
            notes.append(
                f"Insurance review note for '{row.service_name}' ({format_inr(row.billed_amount)}): "
                f"{row.coverage_status} — {row.explanation}"
            )
    return notes


def generate_dispute_letter(
    request: DisputeGenerateRequestSchema,
    db: Session | None = None,
) -> DisputeLetterRecordSchema:
    """Generate and persist a structured, editable dispute letter from reviewed audit and insurance data."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        today_str = date.today().strftime("%d %B %Y")
        dispute_id = f"DSP-{uuid4().hex[:8].upper()}"

        missing_placeholders: list[str] = []

        hospital_name = (request.header.hospital_name or "").strip() or None
        bill_number = (request.header.bill_number or "").strip() or None
        bill_date = (request.header.bill_date or "").strip() or None

        hospital_display = hospital_name or "[Hospital Name]"
        bill_number_display = bill_number or "[Bill Number]"
        bill_date_display = bill_date or "[Bill Date]"

        if not hospital_name:
            missing_placeholders.append("hospital_name")
        if not bill_number:
            missing_placeholders.append("bill_number")
        if not bill_date:
            missing_placeholders.append("bill_date")

        patient = request.patient
        patient_name = (patient.patient_name or "").strip() if patient and patient.patient_name else None
        patient_id = (patient.patient_id or "").strip() if patient and patient.patient_id else None
        contact_info = (patient.contact_info or "").strip() if patient and patient.contact_info else None
        policy_number = (patient.policy_number or "").strip() if patient and patient.policy_number else None
        insurer_name = (patient.insurer_name or "").strip() if patient and patient.insurer_name else None

        patient_name_display = patient_name or "[Patient Full Name]"
        patient_id_display = patient_id or "[Patient ID / UHID]"
        contact_display = contact_info or "[Patient Phone / Email]"

        if not patient_name:
            missing_placeholders.append("patient_name")
        if not patient_id:
            missing_placeholders.append("patient_id")
        if not contact_info:
            missing_placeholders.append("contact_info")

        included_findings = [
            f
            for f in request.findings
            if f.reviewer_status != "dismissed"
            and (f.reviewer_status == "confirmed" or request.include_needs_review)
        ]

        disputed_items: list[DisputedItemDetailSchema] = []
        for f in included_findings:
            is_confirmed = f.reviewer_status == "confirmed"
            ver_label = (
                "Reviewer Confirmed Discrepancy"
                if is_confirmed
                else "Potential Discrepancy (Unverified — Pending Clarification)"
            )
            reason_text = f.explanation
            if f.rule_verification_status == "illustrative_sample" and "illustrative" not in reason_text.lower():
                reason_text = f"{reason_text} (Flagged against illustrative sample benchmark.)"

            disputed_items.append(
                DisputedItemDetailSchema(
                    item_id=f.item_id,
                    service_name=f.service_name,
                    issue_category=f.issue_category,
                    severity=f.severity,
                    verification_label=ver_label,
                    reason=reason_text,
                    original_amount=round(f.original_amount, 2),
                    disputed_amount=round(f.potential_disputed_amount, 2),
                    reviewer_status=f.reviewer_status,
                )
            )

        total_disputed_amount = round(sum(item.disputed_amount for item in disputed_items), 2)
        total_bill_amount = round(
            request.header.total_amount
            if request.header.total_amount is not None
            else (
                request.insurance.total_hospital_bill
                if request.insurance and request.insurance.total_hospital_bill is not None
                else 0.0
            ),
            2,
        )

        insurance_notes = _build_insurance_notes(request)

        recipient = (
            f"The Billing Manager / Patient Accounts Department\n"
            f"{hospital_display}\n"
            f"[Hospital Address / Billing Desk Email]"
        )
        subject = f"Request for Review of Hospital Bill (Bill No: {bill_number_display})"

        lines: list[str] = [
            f"Date: {today_str}",
            "",
            "Patient & Bill Reference Details:",
            f"- Patient Name: {patient_name_display}",
            f"- Patient ID / UHID: {patient_id_display}",
            f"- Hospital Name: {hospital_display}",
            f"- Bill Number: {bill_number_display}",
            f"- Bill Date: {bill_date_display}",
            f"- Total Billed Amount: {format_inr(total_bill_amount)}" if total_bill_amount > 0 else "- Total Billed Amount: [Total Billed Amount (₹)]",
        ]
        if insurer_name or policy_number:
            lines.append(f"- Insurance Provider / Policy No.: {insurer_name or '[Insurer Name]'} / {policy_number or '[Policy Number]'}")

        lines.extend(
            [
                "",
                "Dear Billing Department,",
                "",
                f"I am writing to respectfully request a pre-payment billing review and itemized clarification for hospital bill {bill_number_display} dated {bill_date_display} issued by {hospital_display}.",
                "",
            ]
        )

        if disputed_items:
            lines.append(
                f"During a structured review of the itemized statement, {len(disputed_items)} line-item "
                f"discrepancy/review item(s) totaling {format_inr(total_disputed_amount)} were identified for clarification:"
            )
            lines.append("")
            for idx, item in enumerate(disputed_items, start=1):
                cat_label = _CATEGORY_LABELS.get(item.issue_category, item.issue_category.replace("_", " ").title())
                lines.append(
                    f"{idx}. {item.service_name} — {cat_label} [{item.verification_label}] | "
                    f"Billed: {format_inr(item.original_amount)} | Requested Review: {format_inr(item.disputed_amount)}"
                )
                lines.append(f"   Reason: {item.reason}")
            lines.extend(
                [
                    "",
                    f"Total Amount Requested for Review: {format_inr(total_disputed_amount)}",
                    "",
                ]
            )
        else:
            lines.extend(
                [
                    "No specific line-item anomalies were confirmed in the automated pre-payment check; however, I kindly request a complete itemized breakdown with supporting department codes and tariff details prior to final settlement.",
                    "",
                    f"Total Amount Requested for Review: {format_inr(0.0)}",
                    "",
                ]
            )

        lines.append("Supporting Evidence & Observations:")
        lines.append(
            "- Enclosed / Referenced Document: Itemized hospital statement "
            f"{bill_number_display} ({bill_date_display})."
        )
        if any(item.reviewer_status == "needs_review" for item in disputed_items):
            lines.append(
                "- Items marked 'Potential Discrepancy (Unverified)' are flagged for verification against actual clinical administration logs and hospital tariff schedules."
            )
        for note in insurance_notes:
            lines.append(f"- {note}")

        lines.extend(
            [
                "",
                "Requested Action:",
                "Kindly provide a line-by-line itemized clarification, supporting clinical/pharmacy administration records where applicable, and a revised or corrected hospital bill reflecting any confirmed adjustments prior to final payment.",
                "",
                "Thank you for your prompt assistance and transparent review.",
                "",
                "Sincerely,",
                "[Patient / Authorized Representative Signature]",
                f"Name: {patient_name_display}",
                f"Contact: {contact_display}",
                f"Date: {today_str}",
            ]
        )

        audited_bill_pk: int | None = None
        if request.audit_id:
            bill_row = session.execute(
                select(AuditedBill).where(AuditedBill.audit_id == request.audit_id)
            ).scalar_one_or_none()
            if bill_row:
                audited_bill_pk = bill_row.id

        row = DisputeLetter(
            dispute_id=dispute_id,
            audited_bill_id=audited_bill_pk,
            status="Draft",
            currency="INR",
            generation_mode="structured_template",
            letter_date=today_str,
            recipient=recipient,
            subject=subject,
            letter_body="\n".join(lines),
            hospital_name=hospital_name,
            bill_number=bill_number,
            bill_date=bill_date,
            total_bill_amount=total_bill_amount,
            total_disputed_amount=total_disputed_amount,
            disputed_items_json=[item.model_dump() for item in disputed_items],
            insurance_notes_json=insurance_notes,
            missing_placeholders_json=missing_placeholders,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _model_to_schema(row)
    finally:
        if owns_session:
            session.close()


def update_dispute_letter(
    dispute_id: str,
    update: DisputeLetterUpdateSchema,
    db: Session | None = None,
) -> DisputeLetterRecordSchema:
    """Update an existing Draft dispute letter before approval."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        row = session.execute(
            select(DisputeLetter).where(DisputeLetter.dispute_id == dispute_id)
        ).scalar_one_or_none()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Dispute letter '{dispute_id}' was not found.",
            )
        if row.status == "Approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Approved dispute letters cannot be edited. Generate a new draft to make changes.",
            )

        if update.recipient is not None:
            row.recipient = update.recipient
        if update.subject is not None:
            row.subject = update.subject
        if update.letter_body is not None:
            row.letter_body = update.letter_body
        if update.disputed_items is not None:
            row.disputed_items_json = [item.model_dump() for item in update.disputed_items]
            row.total_disputed_amount = round(sum(item.disputed_amount for item in update.disputed_items), 2)

        row.updated_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(row)
        return _model_to_schema(row)
    finally:
        if owns_session:
            session.close()


def approve_dispute_letter(
    dispute_id: str,
    payload: DisputeApproveRequestSchema | None = None,
    db: Session | None = None,
) -> DisputeLetterRecordSchema:
    """Approve a Draft dispute letter for export and submission."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        row = session.execute(
            select(DisputeLetter).where(DisputeLetter.dispute_id == dispute_id)
        ).scalar_one_or_none()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Dispute letter '{dispute_id}' was not found.",
            )

        if row.status == "Approved":
            return _model_to_schema(row)

        now_utc = datetime.now(timezone.utc)
        approved_by = (payload.approved_by or "").strip() if payload and payload.approved_by else None
        row.status = "Approved"
        row.approved_by = approved_by or "Reviewer"
        row.approved_at = now_utc
        row.updated_at = now_utc
        session.commit()
        session.refresh(row)
        return _model_to_schema(row)
    finally:
        if owns_session:
            session.close()
