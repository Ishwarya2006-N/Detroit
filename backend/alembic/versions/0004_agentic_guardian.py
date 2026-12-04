"""agentic_guardian

Revision ID: 0004_agentic_guardian
Revises: 0003_evidence_safe_page_preview
Create Date: 2026-12-03 03:40:00.000000

Additive-only migration for Innovation 2: Agentic AI Pre-Bill Guardian.
Preserves all existing tables and records from migrations 0001-0003.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0004_agentic_guardian"
down_revision: Union[str, Sequence[str], None] = "0003_evidence_safe_page_preview"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create additive tables for Pre-Bill Guardian sessions, per-agent results, and human review approvals."""
    op.create_table(
        "guardian_sessions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.String(length=32), nullable=False),
        sa.Column("audited_bill_id", sa.Integer(), nullable=True),
        sa.Column("bill_reference", sa.String(length=64), nullable=False),
        sa.Column("session_status", sa.String(length=40), nullable=False),
        sa.Column("readiness_status", sa.String(length=50), nullable=False),
        sa.Column("human_approval_required", sa.Boolean(), nullable=False),
        sa.Column("human_approved", sa.Boolean(), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("total_billed_amount", sa.Float(), nullable=False),
        sa.Column("confirmed_financial_amount", sa.Float(), nullable=False),
        sa.Column("potential_financial_impact", sa.Float(), nullable=False),
        sa.Column("unverified_amount", sa.Float(), nullable=False),
        sa.Column("verified_baseline_amount", sa.Float(), nullable=False),
        sa.Column("linked_audit_id", sa.String(length=32), nullable=True),
        sa.Column("linked_evaluation_id", sa.String(length=32), nullable=True),
        sa.Column("linked_dispute_id", sa.String(length=32), nullable=True),
        sa.Column("execution_dag_json", sa.JSON(), nullable=False),
        sa.Column("financial_breakdown_json", sa.JSON(), nullable=False),
        sa.Column("action_checklist_json", sa.JSON(), nullable=False),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audited_bill_id"], ["audited_bills.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_guardian_sessions_audited_bill_id"), "guardian_sessions", ["audited_bill_id"], unique=False)
    op.create_index(op.f("ix_guardian_sessions_bill_reference"), "guardian_sessions", ["bill_reference"], unique=False)
    op.create_index(op.f("ix_guardian_sessions_created_at"), "guardian_sessions", ["created_at"], unique=False)
    op.create_index(op.f("ix_guardian_sessions_session_id"), "guardian_sessions", ["session_id"], unique=True)
    op.create_index(op.f("ix_guardian_sessions_session_status"), "guardian_sessions", ["session_status"], unique=False)

    op.create_table(
        "guardian_agent_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("guardian_session_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.String(length=32), nullable=False),
        sa.Column("execution_order", sa.Integer(), nullable=False),
        sa.Column("agent_key", sa.String(length=50), nullable=False),
        sa.Column("agent_name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("highlights_json", sa.JSON(), nullable=False),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("output_payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["guardian_session_id"], ["guardian_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_guardian_agent_results_agent_key"), "guardian_agent_results", ["agent_key"], unique=False)
    op.create_index(
        op.f("ix_guardian_agent_results_guardian_session_id"),
        "guardian_agent_results",
        ["guardian_session_id"],
        unique=False,
    )
    op.create_index(op.f("ix_guardian_agent_results_session_id"), "guardian_agent_results", ["session_id"], unique=False)
    op.create_index("ix_guardian_agent_session_key", "guardian_agent_results", ["session_id", "agent_key"], unique=False)

    op.create_table(
        "guardian_reviews",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("review_id", sa.String(length=32), nullable=False),
        sa.Column("guardian_session_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.String(length=32), nullable=False),
        sa.Column("decision", sa.String(length=50), nullable=False),
        sa.Column("reviewer_role", sa.String(length=100), nullable=False),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("approved_action_ids_json", sa.JSON(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["guardian_session_id"], ["guardian_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_guardian_reviews_decision"), "guardian_reviews", ["decision"], unique=False)
    op.create_index(op.f("ix_guardian_reviews_guardian_session_id"), "guardian_reviews", ["guardian_session_id"], unique=False)
    op.create_index(op.f("ix_guardian_reviews_review_id"), "guardian_reviews", ["review_id"], unique=True)
    op.create_index(op.f("ix_guardian_reviews_session_id"), "guardian_reviews", ["session_id"], unique=False)


def downgrade() -> None:
    """Drop only the additive Pre-Bill Guardian tables."""
    op.drop_index(op.f("ix_guardian_reviews_session_id"), table_name="guardian_reviews")
    op.drop_index(op.f("ix_guardian_reviews_review_id"), table_name="guardian_reviews")
    op.drop_index(op.f("ix_guardian_reviews_guardian_session_id"), table_name="guardian_reviews")
    op.drop_index(op.f("ix_guardian_reviews_decision"), table_name="guardian_reviews")
    op.drop_table("guardian_reviews")

    op.drop_index("ix_guardian_agent_session_key", table_name="guardian_agent_results")
    op.drop_index(op.f("ix_guardian_agent_results_session_id"), table_name="guardian_agent_results")
    op.drop_index(op.f("ix_guardian_agent_results_guardian_session_id"), table_name="guardian_agent_results")
    op.drop_index(op.f("ix_guardian_agent_results_agent_key"), table_name="guardian_agent_results")
    op.drop_table("guardian_agent_results")

    op.drop_index(op.f("ix_guardian_sessions_session_status"), table_name="guardian_sessions")
    op.drop_index(op.f("ix_guardian_sessions_session_id"), table_name="guardian_sessions")
    op.drop_index(op.f("ix_guardian_sessions_created_at"), table_name="guardian_sessions")
    op.drop_index(op.f("ix_guardian_sessions_bill_reference"), table_name="guardian_sessions")
    op.drop_index(op.f("ix_guardian_sessions_audited_bill_id"), table_name="guardian_sessions")
    op.drop_table("guardian_sessions")
