"""Additive SQLAlchemy 2.0 ORM models for Innovation 3: Patient Financial Digital Twin.

Privacy & safety note:
- Uses pseudonymous patient IDs only; never stores patient names, DOB, phone numbers,
  emails, national IDs, addresses, or raw insurance policy numbers.
- Strictly separates explicitly authorised linked records (actual records),
  insurance coverage estimates, and hypothetical What-If simulation scenarios.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DigitalTwinProfile(Base):
    """Pseudonymous financial profile holding non-PII policy coverage parameters."""

    __tablename__ = "digital_twin_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    profile_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)

    provider_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    policy_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    network_status: Mapped[str] = mapped_column(String(40), default="unknown", nullable=False)
    policy_year_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    policy_year_start: Mapped[str | None] = mapped_column(String(20), nullable=True)
    policy_year_end: Mapped[str | None] = mapped_column(String(20), nullable=True)

    annual_sum_insured: Mapped[float | None] = mapped_column(Float, nullable=True)
    annual_deductible: Mapped[float | None] = mapped_column(Float, nullable=True)
    copay_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    room_rent_limit_per_day: Mapped[float | None] = mapped_column(Float, nullable=True)
    policy_conditions_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    authorization_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    authorization_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    record_links: Mapped[list["DigitalTwinRecordLink"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        order_by="DigitalTwinRecordLink.id",
    )
    scenarios: Mapped[list["DigitalTwinScenario"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        order_by="DigitalTwinScenario.id",
    )


class DigitalTwinRecordLink(Base):
    """Explicitly authorised link from a pseudonymous profile to an existing MediAudit record."""

    __tablename__ = "digital_twin_record_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("digital_twin_profiles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    patient_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    record_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    external_ref_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    audited_bill_id: Mapped[int | None] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    insurance_evaluation_id: Mapped[int | None] = mapped_column(
        ForeignKey("insurance_evaluations.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    guardian_session_id: Mapped[int | None] = mapped_column(
        ForeignKey("guardian_sessions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    underlying_audited_bill_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)

    authorization_confirmed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    authorization_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    profile: Mapped["DigitalTwinProfile"] = relationship(back_populates="record_links")

    __table_args__ = (
        UniqueConstraint("profile_id", "record_type", "external_ref_id", name="uq_twin_link_profile_type_ref"),
        Index("ix_twin_links_profile_bill", "profile_id", "underlying_audited_bill_id"),
    )


class DigitalTwinScenario(Base):
    """Persisted hypothetical What-If financial simulation (never modifies actual records)."""

    __tablename__ = "digital_twin_scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("digital_twin_profiles.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    patient_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    scenario_name: Mapped[str] = mapped_column(String(120), nullable=False)
    scenario_type: Mapped[str] = mapped_column(String(48), default="custom_what_if", nullable=False)
    is_hypothetical: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    projected_bill_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    projected_estimated_covered: Mapped[float | None] = mapped_column(Float, nullable=True)
    projected_patient_out_of_pocket: Mapped[float | None] = mapped_column(Float, nullable=True)
    projected_shortfall: Mapped[float | None] = mapped_column(Float, nullable=True)
    post_scenario_remaining_balance: Mapped[float | None] = mapped_column(Float, nullable=True)

    inputs_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    results_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

    profile: Mapped["DigitalTwinProfile"] = relationship(back_populates="scenarios")
