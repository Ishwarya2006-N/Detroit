"""Database-backed Audit History repository and query service (Task 8).

Storage & privacy notice:
- Persists audited bills, findings, and reviewer decisions via SQLAlchemy 2.0
  (PostgreSQL when DATABASE_URL is configured; SQLite fallback otherwise).
- Sensitive patient identifiers and raw bill files are never logged.
"""

from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_session_factory, get_storage_status, init_db
from app.models.audit import AuditedBill, AuditFinding, ReviewerDecision
from app.models.evidence import AuditedBillLineItem
from app.schemas.audit import (
    AuditBillHeaderInputSchema,
    AuditFindingSchema,
    AuditLineItemInputSchema,
    AuditSummaryMetricsSchema,
)
from app.schemas.history_reports import (
    AuditHistoryDetailSchema,
    AuditHistoryListResponseSchema,
    AuditHistoryRecordSchema,
    AuditHistorySummarySchema,
    DisputeLinkStatus,
)


def clear_audit_history(db: Session | None = None) -> None:
    """Clear audit history tables (intended for isolated test setup/teardown)."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()
    try:
        session.execute(delete(ReviewerDecision))
        session.execute(delete(AuditFinding))
        session.execute(delete(AuditedBill))
        session.commit()
    finally:
        if owns_session:
            session.close()


def _derive_audit_status(
    total_findings: int,
    confirmed: int,
    needs_review: int,
    dismissed: int,
) -> str:
    if total_findings == 0:
        return "Completed - No Issues"
    if needs_review > 0:
        return "Pending Review"
    if confirmed > 0:
        return "Reviewed - Discrepancies Confirmed"
    if dismissed > 0:
        return "Reviewed - All Dismissed"
    return "Completed"


def _resolve_dispute_link(bill: AuditedBill) -> tuple[str | None, DisputeLinkStatus]:
    if not bill.dispute_letters:
        return None, "Not Generated"
    latest = max(bill.dispute_letters, key=lambda d: d.created_at)
    dispute_status: DisputeLinkStatus = (
        "Approved" if latest.status == "Approved" else "Draft"
    )
    return latest.dispute_id, dispute_status


def _to_utc_datetime(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_local_date(dt: datetime) -> date:
    """Convert stored UTC/naive timestamp into local calendar date for consistent YYYY-MM-DD filtering."""
    return _to_utc_datetime(dt).astimezone().date()


def _parse_filter_date(raw_value: str | None, param_name: str) -> date | None:
    trimmed = (raw_value or "").strip()
    if not trimmed:
        return None
    try:
        return date.fromisoformat(trimmed)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {param_name} '{trimmed}'. Expected YYYY-MM-DD format.",
        ) from exc


def _bill_to_record_schema(bill: AuditedBill) -> AuditHistoryRecordSchema:
    dispute_id, dispute_status = _resolve_dispute_link(bill)
    return AuditHistoryRecordSchema(
        audit_id=bill.audit_id,
        hospital_name=bill.hospital_name,
        bill_number=bill.bill_number,
        bill_date=bill.bill_date,
        total_bill_amount=round(bill.total_bill_amount, 2),
        audited_line_items_count=bill.audited_line_items_count,
        flagged_findings_count=bill.flagged_findings_count,
        confirmed_findings_count=bill.confirmed_findings_count,
        needs_review_findings_count=bill.needs_review_findings_count,
        dismissed_findings_count=bill.dismissed_findings_count,
        potential_disputed_amount=round(bill.potential_disputed_amount, 2),
        confirmed_disputed_amount=round(bill.confirmed_disputed_amount, 2),
        audit_timestamp=_to_utc_datetime(bill.created_at),
        audit_status=bill.audit_status,
        dispute_id=dispute_id,
        dispute_status=dispute_status,
        category_counts=dict(bill.category_counts or {}),
        severity_counts=dict(bill.severity_counts or {}),
        is_sample_preview=False,
    )


def _bill_to_detail_schema(bill: AuditedBill) -> AuditHistoryDetailSchema:
    base = _bill_to_record_schema(bill)
    findings_out: list[AuditFindingSchema] = []
    for f in bill.findings:
        decision = f.reviewer_decision.decision_status if f.reviewer_decision else "needs_review"
        findings_out.append(
            AuditFindingSchema(
                finding_id=f.finding_id,
                item_id=f.item_id,
                row_numbers=list(f.row_numbers or []),
                service_name=f.service_name,
                issue_category=f.issue_category,  # type: ignore[arg-type]
                severity=f.severity,  # type: ignore[arg-type]
                explanation=f.explanation,
                original_amount=round(f.original_amount, 2),
                potential_disputed_amount=round(f.potential_disputed_amount, 2),
                rule_id=f.rule_id,
                rule_verification_status=f.rule_verification_status,  # type: ignore[arg-type]
                rule_source_label=f.rule_source_label,
                reviewer_status=decision,  # type: ignore[arg-type]
            )
        )
    return AuditHistoryDetailSchema(**base.model_dump(), findings=findings_out)


def record_audit_run(
    header: AuditBillHeaderInputSchema,
    summary: AuditSummaryMetricsSchema,
    findings: list[AuditFindingSchema],
    db: Session | None = None,
    line_items: list[AuditLineItemInputSchema] | None = None,
    normalized_names: dict[str, str] | None = None,
) -> str:
    """Persist an audited bill, its findings, reviewed line items, and initial reviewer decisions."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        audit_id = f"AUD-{uuid4().hex[:8].upper()}"
        audit_status = _derive_audit_status(
            total_findings=summary.total_findings,
            confirmed=summary.confirmed_count,
            needs_review=summary.needs_review_count,
            dismissed=summary.dismissed_count,
        )

        bill = AuditedBill(
            audit_id=audit_id,
            hospital_name=(header.hospital_name or "").strip() or None,
            bill_number=(header.bill_number or "").strip() or None,
            bill_date=(header.bill_date or "").strip() or None,
            currency="INR",
            total_bill_amount=round(summary.total_billed_amount, 2),
            audited_line_items_count=summary.total_line_items_audited,
            flagged_findings_count=summary.total_findings,
            confirmed_findings_count=summary.confirmed_count,
            needs_review_findings_count=summary.needs_review_count,
            dismissed_findings_count=summary.dismissed_count,
            potential_disputed_amount=round(summary.potential_disputed_amount, 2),
            confirmed_disputed_amount=round(summary.confirmed_disputed_amount, 2),
            audit_status=audit_status,
            category_counts=dict(summary.category_counts),
            severity_counts=dict(summary.severity_counts),
        )
        session.add(bill)
        session.flush()

        for f in findings:
            finding_row = AuditFinding(
                audited_bill_id=bill.id,
                finding_id=f.finding_id,
                item_id=f.item_id,
                row_numbers=list(f.row_numbers),
                service_name=f.service_name,
                issue_category=f.issue_category,
                severity=f.severity,
                explanation=f.explanation,
                original_amount=round(f.original_amount, 2),
                potential_disputed_amount=round(f.potential_disputed_amount, 2),
                rule_id=f.rule_id,
                rule_verification_status=f.rule_verification_status,
                rule_source_label=f.rule_source_label,
            )
            session.add(finding_row)
            session.flush()

            decision_row = ReviewerDecision(
                audit_finding_id=finding_row.id,
                audited_bill_id=bill.id,
                decision_status=f.reviewer_status,
            )
            session.add(decision_row)

        if line_items:
            for row_num, item in enumerate(line_items, start=1):
                qty = item.quantity
                unit = item.unit_price
                tot = item.total_amount
                if tot is None and qty is not None and unit is not None:
                    tot = round(qty * unit, 2)
                norm = (
                    normalized_names.get(item.item_id)
                    if normalized_names
                    else None
                ) or item.service_name.lower().strip()
                session.add(
                    AuditedBillLineItem(
                        audited_bill_id=bill.id,
                        item_id=item.item_id,
                        row_number=row_num,
                        service_name=item.service_name,
                        normalized_service_name=norm,
                        quantity=qty,
                        unit_price=unit,
                        total_amount=round(tot, 2) if tot is not None else None,
                    )
                )

        session.commit()
        return audit_id
    finally:
        if owns_session:
            session.close()


def sync_audit_review(
    audit_id: str | None,
    confirmed_count: int,
    dismissed_count: int,
    needs_review_count: int,
    confirmed_disputed_amount: float,
    active_disputed_amount: float,
    finding_decisions: dict[str, str] | None = None,
    db: Session | None = None,
) -> None:
    """Update reviewer decisions and summary metrics for an audited bill in the database."""
    if not audit_id:
        return

    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        stmt = (
            select(AuditedBill)
            .options(selectinload(AuditedBill.findings).selectinload(AuditFinding.reviewer_decision))
            .where(AuditedBill.audit_id == audit_id)
        )
        bill = session.execute(stmt).scalar_one_or_none()
        if not bill:
            return

        now_utc = datetime.now(timezone.utc)
        if finding_decisions:
            for f in bill.findings:
                if f.finding_id in finding_decisions:
                    new_dec = finding_decisions[f.finding_id]
                    if f.reviewer_decision is not None:
                        f.reviewer_decision.decision_status = new_dec
                        f.reviewer_decision.decided_at = now_utc
                    else:
                        session.add(
                            ReviewerDecision(
                                audit_finding_id=f.id,
                                audited_bill_id=bill.id,
                                decision_status=new_dec,
                                decided_at=now_utc,
                            )
                        )

        bill.confirmed_findings_count = confirmed_count
        bill.dismissed_findings_count = dismissed_count
        bill.needs_review_findings_count = needs_review_count
        bill.confirmed_disputed_amount = round(confirmed_disputed_amount, 2)
        bill.potential_disputed_amount = round(active_disputed_amount, 2)
        bill.audit_status = _derive_audit_status(
            total_findings=bill.flagged_findings_count,
            confirmed=confirmed_count,
            needs_review=needs_review_count,
            dismissed=dismissed_count,
        )
        session.commit()
    finally:
        if owns_session:
            session.close()


def filter_history_records(
    search: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    audit_status: str | None = None,
    db: Session | None = None,
) -> list[AuditedBill]:
    """Query audited bills from the database ordered newest-first."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        stmt = (
            select(AuditedBill)
            .options(
                selectinload(AuditedBill.dispute_letters),
                selectinload(AuditedBill.findings).selectinload(AuditFinding.reviewer_decision),
            )
            .order_by(AuditedBill.created_at.desc(), AuditedBill.id.desc())
        )

        norm_search = (search or "").strip()
        if norm_search:
            like_pattern = f"%{norm_search}%"
            stmt = stmt.where(
                or_(
                    AuditedBill.audit_id.ilike(like_pattern),
                    AuditedBill.hospital_name.ilike(like_pattern),
                    AuditedBill.bill_number.ilike(like_pattern),
                )
            )

        norm_status = (audit_status or "").strip()
        if norm_status and norm_status.lower() != "all":
            stmt = stmt.where(AuditedBill.audit_status == norm_status)

        bills = list(session.execute(stmt).scalars().all())

        parsed_start = _parse_filter_date(start_date, "start_date")
        parsed_end = _parse_filter_date(end_date, "end_date")
        if parsed_start and parsed_end and parsed_start > parsed_end:
            return []

        if parsed_start or parsed_end:
            date_filtered: list[AuditedBill] = []
            for bill in bills:
                bill_day = _to_local_date(bill.created_at)
                if parsed_start and bill_day < parsed_start:
                    continue
                if parsed_end and bill_day > parsed_end:
                    continue
                date_filtered.append(bill)
            return date_filtered

        return bills
    finally:
        if owns_session:
            session.close()


def list_audit_history(
    search: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    audit_status: str | None = None,
    db: Session | None = None,
) -> AuditHistoryListResponseSchema:
    """List persistent audit history records matching filters."""
    bills = filter_history_records(
        search=search,
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )
    records = [_bill_to_record_schema(b) for b in bills]
    storage = get_storage_status()

    return AuditHistoryListResponseSchema(
        storage_mode=str(storage["storage_mode"]),
        storage_notice=str(storage["storage_notice"]),
        currency="INR",
        currency_symbol="₹",
        total_count=len(records),
        records=records,
    )


def get_audit_history_detail(audit_id: str, db: Session | None = None) -> AuditHistoryDetailSchema:
    """Retrieve a single audited bill record with line-item findings and reviewer decisions."""
    init_db()
    owns_session = db is None
    session = db or get_session_factory()()

    try:
        stmt = (
            select(AuditedBill)
            .options(
                selectinload(AuditedBill.dispute_letters),
                selectinload(AuditedBill.findings).selectinload(AuditFinding.reviewer_decision),
            )
            .where(AuditedBill.audit_id == audit_id)
        )
        bill = session.execute(stmt).scalar_one_or_none()
        if not bill:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Audit history record '{audit_id}' was not found.",
            )
        return _bill_to_detail_schema(bill)
    finally:
        if owns_session:
            session.close()


def get_audit_history_summary(
    start_date: str | None = None,
    end_date: str | None = None,
    audit_status: str | None = None,
    db: Session | None = None,
) -> AuditHistorySummarySchema:
    """Compute aggregate KPIs, category distribution, and daily activity from database records."""
    bills = filter_history_records(
        start_date=start_date,
        end_date=end_date,
        audit_status=audit_status,
        db=db,
    )

    status_dist: dict[str, int] = {}
    category_dist: dict[str, int] = {
        "duplicate_charge": 0,
        "unusual_price": 0,
        "excess_quantity": 0,
        "non_covered_item": 0,
    }
    daily_map: dict[str, dict] = {}

    total_billed = 0.0
    total_flagged = 0
    total_confirmed = 0
    total_pending = 0
    total_dismissed = 0
    total_potential_disp = 0.0
    total_confirmed_disp = 0.0

    for bill in bills:
        total_billed += bill.total_bill_amount
        total_flagged += bill.flagged_findings_count
        total_confirmed += bill.confirmed_findings_count
        total_pending += bill.needs_review_findings_count
        total_dismissed += bill.dismissed_findings_count
        total_potential_disp += bill.potential_disputed_amount
        total_confirmed_disp += bill.confirmed_disputed_amount

        status_dist[bill.audit_status] = status_dist.get(bill.audit_status, 0) + 1
        for cat, cnt in (bill.category_counts or {}).items():
            category_dist[cat] = category_dist.get(cat, 0) + cnt

        day_key = _to_local_date(bill.created_at).isoformat()
        if day_key not in daily_map:
            daily_map[day_key] = {
                "date": day_key,
                "bills_audited": 0,
                "flagged_findings": 0,
                "billed_amount": 0.0,
                "disputed_amount": 0.0,
            }
        daily_map[day_key]["bills_audited"] += 1
        daily_map[day_key]["flagged_findings"] += bill.flagged_findings_count
        daily_map[day_key]["billed_amount"] = round(
            daily_map[day_key]["billed_amount"] + bill.total_bill_amount, 2
        )
        daily_map[day_key]["disputed_amount"] = round(
            daily_map[day_key]["disputed_amount"] + bill.potential_disputed_amount, 2
        )

    daily_activity = [daily_map[k] for k in sorted(daily_map.keys())]
    storage = get_storage_status()

    return AuditHistorySummarySchema(
        storage_mode=str(storage["storage_mode"]),
        storage_notice=str(storage["storage_notice"]),
        currency="INR",
        currency_symbol="₹",
        total_bills_audited=len(bills),
        total_billed_amount=round(total_billed, 2),
        total_flagged_findings=total_flagged,
        confirmed_findings=total_confirmed,
        pending_review_findings=total_pending,
        dismissed_findings=total_dismissed,
        total_potential_disputed_amount=round(total_potential_disp, 2),
        total_confirmed_disputed_amount=round(total_confirmed_disp, 2),
        audit_status_distribution=status_dist,
        category_distribution=category_dist,
        daily_activity=daily_activity,
    )
