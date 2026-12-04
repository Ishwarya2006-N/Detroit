"""SQLAlchemy 2.0 ORM models for audited bills, findings, and reviewer decisions."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.dispute import DisputeLetter
    from app.models.insurance import InsuranceEvaluation


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuditedBill(Base):
    """Persistent record of an audited hospital bill and its summary metrics."""

    __tablename__ = "audited_bills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    hospital_name: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    bill_number: Mapped[str | None] = mapped_column(String(100), index=True, nullable=True)
    bill_date: Mapped[str | None] = mapped_column(String(50), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    total_bill_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    audited_line_items_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    flagged_findings_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confirmed_findings_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    needs_review_findings_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dismissed_findings_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    potential_disputed_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    confirmed_disputed_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    audit_status: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    category_counts: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    severity_counts: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    findings: Mapped[list["AuditFinding"]] = relationship(
        back_populates="audited_bill",
        cascade="all, delete-orphan",
        order_by="AuditFinding.id",
    )
    dispute_letters: Mapped[list["DisputeLetter"]] = relationship(back_populates="audited_bill")
    insurance_evaluations: Mapped[list["InsuranceEvaluation"]] = relationship(back_populates="audited_bill")

    __table_args__ = (
        Index("ix_audited_bills_hospital_bill_no", "hospital_name", "bill_number"),
    )


class AuditFinding(Base):
    """Individual billing discrepancy flagged during a hospital bill audit."""

    __tablename__ = "audit_findings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audited_bill_id: Mapped[int] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    finding_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    item_id: Mapped[str] = mapped_column(String(64), nullable=False)
    row_numbers: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    service_name: Mapped[str] = mapped_column(String(300), nullable=False)
    issue_category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    original_amount: Mapped[float] = mapped_column(Float, nullable=False)
    potential_disputed_amount: Mapped[float] = mapped_column(Float, nullable=False)
    rule_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    rule_verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    rule_source_label: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    audited_bill: Mapped["AuditedBill"] = relationship(back_populates="findings")
    reviewer_decision: Mapped["ReviewerDecision | None"] = relationship(
        back_populates="finding",
        uselist=False,
        cascade="all, delete-orphan",
    )


class ReviewerDecision(Base):
    """Reviewer confirmation, dismissal, or review decision for an audit finding."""

    __tablename__ = "reviewer_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_finding_id: Mapped[int] = mapped_column(
        ForeignKey("audit_findings.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    audited_bill_id: Mapped[int] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    decision_status: Mapped[str] = mapped_column(String(30), index=True, default="needs_review", nullable=False)
    reviewer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    finding: Mapped["AuditFinding"] = relationship(back_populates="reviewer_decision")
