"""SQLAlchemy 2.0 ORM model for insurance coverage evaluation summaries.

Privacy note: Stores only necessary summary and policy-category metadata without
storing raw policy numbers or patient personal identifiers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.audit import AuditedBill


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class InsuranceEvaluation(Base):
    """Persistent non-sensitive summary of an insurance coverage verification check."""

    __tablename__ = "insurance_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evaluation_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    audited_bill_id: Mapped[int | None] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    provider_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    policy_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    network_status: Mapped[str] = mapped_column(String(40), default="unknown", nullable=False)
    policy_complete: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    coverage_status: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    total_hospital_bill: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    estimated_covered_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    estimated_non_covered_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    patient_payable_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    remaining_insurance_balance: Mapped[float | None] = mapped_column(Float, nullable=True)
    deductible_applied: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    copay_applied: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    sum_insured_shortfall: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

    audited_bill: Mapped["AuditedBill | None"] = relationship(back_populates="insurance_evaluations")
