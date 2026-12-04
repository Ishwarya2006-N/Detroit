"""Additive SQLAlchemy 2.0 ORM models for Innovation 5: Privacy-Preserving Healthcare Intelligence Network.

Privacy & safety note:
- Stores only simulated node metadata, training configuration, round convergence telemetry,
  payload-type privacy audits, and model version checksums/weights.
- Never stores or ingests real patient records or raw hospital feature matrices/labels
  in central aggregator tables.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FederatedNode(Base):
    """Registered simulated hospital node participating in the federated prototype."""

    __tablename__ = "federated_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    node_id: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    hospital_profile: Mapped[str] = mapped_column(String(160), nullable=False)
    connection_status: Mapped[str] = mapped_column(String(32), default="online", index=True, nullable=False)
    synthetic_sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    train_sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    val_sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dataset_partition_tag: Mapped[str] = mapped_column(String(64), nullable=False)
    distribution_summary_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class FederatedExperiment(Base):
    """Persisted metadata and honest privacy/security disclosures for a federated run."""

    __tablename__ = "federated_experiments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    experiment_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    experiment_name: Mapped[str] = mapped_column(String(140), nullable=False)
    status: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    deployment_mode: Mapped[str] = mapped_column(
        String(64),
        default="in_process_flower_prototype",
        nullable=False,
    )

    num_rounds_requested: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    num_rounds_completed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    local_epochs: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    learning_rate: Mapped[float] = mapped_column(Float, default=0.02, nullable=False)
    min_available_clients: Mapped[int] = mapped_column(Integer, default=2, nullable=False)

    aggregation_mode: Mapped[str] = mapped_column(String(64), default="standard_fedavg", nullable=False)
    secure_aggregation_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    secure_aggregation_level: Mapped[str] = mapped_column(
        String(64),
        default="none_standard_fedavg",
        nullable=False,
    )

    dp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    dp_clipping_norm: Mapped[float | None] = mapped_column(Float, nullable=True)
    dp_noise_multiplier: Mapped[float | None] = mapped_column(Float, nullable=True)
    formal_dp_guarantee_claimed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    privacy_accountant_present: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    local_vs_federated_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    transport_privacy_audit_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    disclosures_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

    rounds: Mapped[list["FederatedRound"]] = relationship(
        back_populates="experiment",
        cascade="all, delete-orphan",
        order_by="FederatedRound.round_number",
    )
    model_versions: Mapped[list["FederatedModelVersion"]] = relationship(
        back_populates="experiment",
        cascade="all, delete-orphan",
        order_by="FederatedModelVersion.id",
    )


class FederatedRound(Base):
    """Per-round federated aggregation metrics, dropout logs, and transport audit."""

    __tablename__ = "federated_rounds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    experiment_db_id: Mapped[int] = mapped_column(
        ForeignKey("federated_experiments.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    experiment_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    round_status: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    participating_nodes_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    disconnected_nodes_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    total_examples_aggregated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    global_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    global_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    global_precision: Mapped[float | None] = mapped_column(Float, nullable=True)
    global_recall: Mapped[float | None] = mapped_column(Float, nullable=True)
    global_f1: Mapped[float | None] = mapped_column(Float, nullable=True)

    node_updates_metadata_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    experiment: Mapped["FederatedExperiment"] = relationship(back_populates="rounds")


class FederatedModelVersion(Base):
    """Versioned shared PyTorch global model requiring human approval before activation."""

    __tablename__ = "federated_model_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_version: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    experiment_db_id: Mapped[int] = mapped_column(
        ForeignKey("federated_experiments.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    experiment_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    architecture_summary: Mapped[str] = mapped_column(String(160), nullable=False)
    parameter_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    weights_checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    weights_state_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    benchmark_metrics_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)

    approval_status: Mapped[str] = mapped_column(String(32), default="pending_approval", index=True, nullable=False)
    is_active_global: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    reviewer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

    experiment: Mapped["FederatedExperiment"] = relationship(back_populates="model_versions")
