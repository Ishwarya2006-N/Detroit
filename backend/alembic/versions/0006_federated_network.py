"""federated_network

Revision ID: 0006_federated_network
Revises: 0005_patient_digital_twin
Create Date: 2026-12-03 09:10:00.000000

Additive-only migration for Innovation 5: Privacy-Preserving Healthcare Intelligence Network.
Preserves all existing tables and records from migrations 0001-0005.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0006_federated_network"
down_revision: Union[str, Sequence[str], None] = "0005_patient_digital_twin"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create additive tables for simulated hospital nodes, federated experiments, rounds, and model versions."""
    op.create_table(
        "federated_nodes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("node_id", sa.String(length=40), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("hospital_profile", sa.String(length=160), nullable=False),
        sa.Column("connection_status", sa.String(length=32), nullable=False),
        sa.Column("synthetic_sample_count", sa.Integer(), nullable=False),
        sa.Column("train_sample_count", sa.Integer(), nullable=False),
        sa.Column("val_sample_count", sa.Integer(), nullable=False),
        sa.Column("dataset_partition_tag", sa.String(length=64), nullable=False),
        sa.Column("distribution_summary_json", sa.JSON(), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_federated_nodes_connection_status"), "federated_nodes", ["connection_status"], unique=False)
    op.create_index(op.f("ix_federated_nodes_node_id"), "federated_nodes", ["node_id"], unique=True)

    op.create_table(
        "federated_experiments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.String(length=32), nullable=False),
        sa.Column("experiment_name", sa.String(length=140), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("deployment_mode", sa.String(length=64), nullable=False),
        sa.Column("num_rounds_requested", sa.Integer(), nullable=False),
        sa.Column("num_rounds_completed", sa.Integer(), nullable=False),
        sa.Column("local_epochs", sa.Integer(), nullable=False),
        sa.Column("learning_rate", sa.Float(), nullable=False),
        sa.Column("min_available_clients", sa.Integer(), nullable=False),
        sa.Column("aggregation_mode", sa.String(length=64), nullable=False),
        sa.Column("secure_aggregation_active", sa.Boolean(), nullable=False),
        sa.Column("secure_aggregation_level", sa.String(length=64), nullable=False),
        sa.Column("dp_enabled", sa.Boolean(), nullable=False),
        sa.Column("dp_clipping_norm", sa.Float(), nullable=True),
        sa.Column("dp_noise_multiplier", sa.Float(), nullable=True),
        sa.Column("formal_dp_guarantee_claimed", sa.Boolean(), nullable=False),
        sa.Column("privacy_accountant_present", sa.Boolean(), nullable=False),
        sa.Column("local_vs_federated_json", sa.JSON(), nullable=False),
        sa.Column("transport_privacy_audit_json", sa.JSON(), nullable=False),
        sa.Column("disclosures_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_federated_experiments_created_at"), "federated_experiments", ["created_at"], unique=False)
    op.create_index(op.f("ix_federated_experiments_experiment_id"), "federated_experiments", ["experiment_id"], unique=True)
    op.create_index(op.f("ix_federated_experiments_status"), "federated_experiments", ["status"], unique=False)

    op.create_table(
        "federated_rounds",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("experiment_db_id", sa.Integer(), nullable=False),
        sa.Column("experiment_id", sa.String(length=32), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("round_status", sa.String(length=48), nullable=False),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("participating_nodes_json", sa.JSON(), nullable=False),
        sa.Column("disconnected_nodes_json", sa.JSON(), nullable=False),
        sa.Column("total_examples_aggregated", sa.Integer(), nullable=False),
        sa.Column("global_loss", sa.Float(), nullable=True),
        sa.Column("global_accuracy", sa.Float(), nullable=True),
        sa.Column("global_precision", sa.Float(), nullable=True),
        sa.Column("global_recall", sa.Float(), nullable=True),
        sa.Column("global_f1", sa.Float(), nullable=True),
        sa.Column("node_updates_metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["experiment_db_id"], ["federated_experiments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_federated_rounds_experiment_db_id"), "federated_rounds", ["experiment_db_id"], unique=False)
    op.create_index(op.f("ix_federated_rounds_experiment_id"), "federated_rounds", ["experiment_id"], unique=False)
    op.create_index(op.f("ix_federated_rounds_round_status"), "federated_rounds", ["round_status"], unique=False)

    op.create_table(
        "federated_model_versions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("model_version", sa.String(length=32), nullable=False),
        sa.Column("experiment_db_id", sa.Integer(), nullable=False),
        sa.Column("experiment_id", sa.String(length=32), nullable=False),
        sa.Column("architecture_summary", sa.String(length=160), nullable=False),
        sa.Column("parameter_count", sa.Integer(), nullable=False),
        sa.Column("weights_checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("weights_state_json", sa.JSON(), nullable=False),
        sa.Column("benchmark_metrics_json", sa.JSON(), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("is_active_global", sa.Boolean(), nullable=False),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["experiment_db_id"], ["federated_experiments.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_federated_model_versions_approval_status"), "federated_model_versions", ["approval_status"], unique=False)
    op.create_index(op.f("ix_federated_model_versions_created_at"), "federated_model_versions", ["created_at"], unique=False)
    op.create_index(op.f("ix_federated_model_versions_experiment_db_id"), "federated_model_versions", ["experiment_db_id"], unique=False)
    op.create_index(op.f("ix_federated_model_versions_experiment_id"), "federated_model_versions", ["experiment_id"], unique=False)
    op.create_index(op.f("ix_federated_model_versions_is_active_global"), "federated_model_versions", ["is_active_global"], unique=False)
    op.create_index(op.f("ix_federated_model_versions_model_version"), "federated_model_versions", ["model_version"], unique=True)


def downgrade() -> None:
    """Drop additive Federated Network tables only."""
    op.drop_index(op.f("ix_federated_model_versions_model_version"), table_name="federated_model_versions")
    op.drop_index(op.f("ix_federated_model_versions_is_active_global"), table_name="federated_model_versions")
    op.drop_index(op.f("ix_federated_model_versions_experiment_id"), table_name="federated_model_versions")
    op.drop_index(op.f("ix_federated_model_versions_experiment_db_id"), table_name="federated_model_versions")
    op.drop_index(op.f("ix_federated_model_versions_created_at"), table_name="federated_model_versions")
    op.drop_index(op.f("ix_federated_model_versions_approval_status"), table_name="federated_model_versions")
    op.drop_table("federated_model_versions")

    op.drop_index(op.f("ix_federated_rounds_round_status"), table_name="federated_rounds")
    op.drop_index(op.f("ix_federated_rounds_experiment_id"), table_name="federated_rounds")
    op.drop_index(op.f("ix_federated_rounds_experiment_db_id"), table_name="federated_rounds")
    op.drop_table("federated_rounds")

    op.drop_index(op.f("ix_federated_experiments_status"), table_name="federated_experiments")
    op.drop_index(op.f("ix_federated_experiments_experiment_id"), table_name="federated_experiments")
    op.drop_index(op.f("ix_federated_experiments_created_at"), table_name="federated_experiments")
    op.drop_table("federated_experiments")

    op.drop_index(op.f("ix_federated_nodes_node_id"), table_name="federated_nodes")
    op.drop_index(op.f("ix_federated_nodes_connection_status"), table_name="federated_nodes")
    op.drop_table("federated_nodes")
