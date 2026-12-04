"""patient_digital_twin

Revision ID: 0005_patient_digital_twin
Revises: 0004_agentic_guardian
Create Date: 2026-12-03 04:20:00.000000

Additive-only migration for Innovation 3: Patient Financial Digital Twin.
Preserves all existing tables and records from migrations 0001-0004.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0005_patient_digital_twin"
down_revision: Union[str, Sequence[str], None] = "0004_agentic_guardian"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create additive tables for Patient Financial Digital Twin profiles, record links, and What-If scenarios."""
    op.create_table(
        "digital_twin_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("patient_id", sa.String(length=64), nullable=False),
        sa.Column("profile_label", sa.String(length=120), nullable=True),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("provider_name", sa.String(length=200), nullable=True),
        sa.Column("policy_type", sa.String(length=100), nullable=True),
        sa.Column("network_status", sa.String(length=40), nullable=False),
        sa.Column("policy_year_label", sa.String(length=40), nullable=True),
        sa.Column("policy_year_start", sa.String(length=20), nullable=True),
        sa.Column("policy_year_end", sa.String(length=20), nullable=True),
        sa.Column("annual_sum_insured", sa.Float(), nullable=True),
        sa.Column("annual_deductible", sa.Float(), nullable=True),
        sa.Column("copay_percentage", sa.Float(), nullable=True),
        sa.Column("room_rent_limit_per_day", sa.Float(), nullable=True),
        sa.Column("policy_conditions_json", sa.JSON(), nullable=False),
        sa.Column("authorization_confirmed", sa.Boolean(), nullable=False),
        sa.Column("authorization_reference", sa.String(length=120), nullable=True),
        sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_digital_twin_profiles_created_at"), "digital_twin_profiles", ["created_at"], unique=False)
    op.create_index(op.f("ix_digital_twin_profiles_patient_id"), "digital_twin_profiles", ["patient_id"], unique=True)

    op.create_table(
        "digital_twin_record_links",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.String(length=64), nullable=False),
        sa.Column("record_type", sa.String(length=32), nullable=False),
        sa.Column("external_ref_id", sa.String(length=64), nullable=False),
        sa.Column("audited_bill_id", sa.Integer(), nullable=True),
        sa.Column("insurance_evaluation_id", sa.Integer(), nullable=True),
        sa.Column("guardian_session_id", sa.Integer(), nullable=True),
        sa.Column("underlying_audited_bill_id", sa.Integer(), nullable=True),
        sa.Column("authorization_confirmed", sa.Boolean(), nullable=False),
        sa.Column("authorization_reference", sa.String(length=120), nullable=True),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audited_bill_id"], ["audited_bills.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["guardian_session_id"], ["guardian_sessions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["insurance_evaluation_id"], ["insurance_evaluations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["profile_id"], ["digital_twin_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("profile_id", "record_type", "external_ref_id", name="uq_twin_link_profile_type_ref"),
    )
    op.create_index(
        op.f("ix_digital_twin_record_links_audited_bill_id"),
        "digital_twin_record_links",
        ["audited_bill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_digital_twin_record_links_external_ref_id"),
        "digital_twin_record_links",
        ["external_ref_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_digital_twin_record_links_guardian_session_id"),
        "digital_twin_record_links",
        ["guardian_session_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_digital_twin_record_links_insurance_evaluation_id"),
        "digital_twin_record_links",
        ["insurance_evaluation_id"],
        unique=False,
    )
    op.create_index(op.f("ix_digital_twin_record_links_patient_id"), "digital_twin_record_links", ["patient_id"], unique=False)
    op.create_index(op.f("ix_digital_twin_record_links_profile_id"), "digital_twin_record_links", ["profile_id"], unique=False)
    op.create_index(
        op.f("ix_digital_twin_record_links_record_type"),
        "digital_twin_record_links",
        ["record_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_digital_twin_record_links_underlying_audited_bill_id"),
        "digital_twin_record_links",
        ["underlying_audited_bill_id"],
        unique=False,
    )
    op.create_index(
        "ix_twin_links_profile_bill",
        "digital_twin_record_links",
        ["profile_id", "underlying_audited_bill_id"],
        unique=False,
    )

    op.create_table(
        "digital_twin_scenarios",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scenario_id", sa.String(length=32), nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.String(length=64), nullable=False),
        sa.Column("scenario_name", sa.String(length=120), nullable=False),
        sa.Column("scenario_type", sa.String(length=48), nullable=False),
        sa.Column("is_hypothetical", sa.Boolean(), nullable=False),
        sa.Column("projected_bill_amount", sa.Float(), nullable=False),
        sa.Column("projected_estimated_covered", sa.Float(), nullable=True),
        sa.Column("projected_patient_out_of_pocket", sa.Float(), nullable=True),
        sa.Column("projected_shortfall", sa.Float(), nullable=True),
        sa.Column("post_scenario_remaining_balance", sa.Float(), nullable=True),
        sa.Column("inputs_json", sa.JSON(), nullable=False),
        sa.Column("results_json", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["profile_id"], ["digital_twin_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_digital_twin_scenarios_created_at"), "digital_twin_scenarios", ["created_at"], unique=False)
    op.create_index(op.f("ix_digital_twin_scenarios_patient_id"), "digital_twin_scenarios", ["patient_id"], unique=False)
    op.create_index(op.f("ix_digital_twin_scenarios_profile_id"), "digital_twin_scenarios", ["profile_id"], unique=False)
    op.create_index(op.f("ix_digital_twin_scenarios_scenario_id"), "digital_twin_scenarios", ["scenario_id"], unique=True)


def downgrade() -> None:
    """Drop additive Patient Financial Digital Twin tables only."""
    op.drop_index(op.f("ix_digital_twin_scenarios_scenario_id"), table_name="digital_twin_scenarios")
    op.drop_index(op.f("ix_digital_twin_scenarios_profile_id"), table_name="digital_twin_scenarios")
    op.drop_index(op.f("ix_digital_twin_scenarios_patient_id"), table_name="digital_twin_scenarios")
    op.drop_index(op.f("ix_digital_twin_scenarios_created_at"), table_name="digital_twin_scenarios")
    op.drop_table("digital_twin_scenarios")

    op.drop_index("ix_twin_links_profile_bill", table_name="digital_twin_record_links")
    op.drop_index(
        op.f("ix_digital_twin_record_links_underlying_audited_bill_id"),
        table_name="digital_twin_record_links",
    )
    op.drop_index(op.f("ix_digital_twin_record_links_record_type"), table_name="digital_twin_record_links")
    op.drop_index(op.f("ix_digital_twin_record_links_profile_id"), table_name="digital_twin_record_links")
    op.drop_index(op.f("ix_digital_twin_record_links_patient_id"), table_name="digital_twin_record_links")
    op.drop_index(
        op.f("ix_digital_twin_record_links_insurance_evaluation_id"),
        table_name="digital_twin_record_links",
    )
    op.drop_index(op.f("ix_digital_twin_record_links_guardian_session_id"), table_name="digital_twin_record_links")
    op.drop_index(op.f("ix_digital_twin_record_links_external_ref_id"), table_name="digital_twin_record_links")
    op.drop_index(op.f("ix_digital_twin_record_links_audited_bill_id"), table_name="digital_twin_record_links")
    op.drop_table("digital_twin_record_links")

    op.drop_index(op.f("ix_digital_twin_profiles_patient_id"), table_name="digital_twin_profiles")
    op.drop_index(op.f("ix_digital_twin_profiles_created_at"), table_name="digital_twin_profiles")
    op.drop_table("digital_twin_profiles")
