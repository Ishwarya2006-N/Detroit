"""SQLAlchemy 2.0 ORM model for hospital bill dispute letters and approvals."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.audit import AuditedBill


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DisputeLetter(Base):
    """Persistent dispute letter draft or approved record."""

    __tablename__ = "dispute_letters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dispute_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    audited_bill_id: Mapped[int | None] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(30), index=True, default="Draft", nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    generation_mode: Mapped[str] = mapped_column(String(50), default="structured_template", nullable=False)
    letter_date: Mapped[str] = mapped_column(String(50), nullable=False)
    recipient: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(String(400), nullable=False)
    letter_body: Mapped[str] = mapped_column(Text, nullable=False)
    hospital_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bill_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    bill_date: Mapped[str | None] = mapped_column(String(50), nullable=True)
    total_bill_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_disputed_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    disputed_items_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    insurance_notes_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    missing_placeholders_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    audited_bill: Mapped["AuditedBill | None"] = relationship(back_populates="dispute_letters")
