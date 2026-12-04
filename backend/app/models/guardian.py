"""Additive SQLAlchemy 2.0 ORM models for Innovation 2: Agentic AI Pre-Bill Guardian.

Privacy & safety note:
- Never store raw uploaded files, raw insurance policy numbers, or patient PII.
- Only store non-sensitive orchestration traces, separated INR financial totals,
  advisory alerts, and mandatory human review records.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class GuardianSession(Base):
    """Persistent state record for a 5-agent Pre-Bill Guardian orchestration session."""

    __tablename__ = "guardian_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    audited_bill_id: Mapped[int | None] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    bill_reference: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    session_status: Mapped[str] = mapped_column(String(40), index=True, default="awaiting_human_review", nullable=False)
    readiness_status: Mapped[str] = mapped_column(String(50), default="human_review_required", nullable=False)
    human_approval_required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    human_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)

    total_billed_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    confirmed_financial_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    potential_financial_impact: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    unverified_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    verified_baseline_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    linked_audit_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    linked_evaluation_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    linked_dispute_id: Mapped[str | None] = mapped_column(String(32), nullable=True)

    execution_dag_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    financial_breakdown_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    action_checklist_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    warnings_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class GuardianAgentResult(Base):
    """Per-agent execution result and telemetry for a Guardian session."""

    __tablename__ = "guardian_agent_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    guardian_session_id: Mapped[int] = mapped_column(
        ForeignKey("guardian_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    session_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    execution_order: Mapped[int] = mapped_column(Integer, nullable=False)
    agent_key: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    agent_name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    highlights_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    warnings_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    output_payload_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        Index("ix_guardian_agent_session_key", "session_id", "agent_key"),
    )


class GuardianReview(Base):
    """Mandatory human reviewer approval or clarification decision for a Guardian session."""

    __tablename__ = "guardian_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    guardian_session_id: Mapped[int] = mapped_column(
        ForeignKey("guardian_sessions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    session_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    decision: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String(100), default="Billing Reviewer", nullable=False)
    reviewer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_action_ids_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
