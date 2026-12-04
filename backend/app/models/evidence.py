"""Additive SQLAlchemy 2.0 ORM models for Innovation 1: Clinical Evidence Intelligence Graph.

Privacy note: Never store raw uploaded file bytes, full unredacted clinical prose,
or patient personal identifiers (name, phone, MRN, address, ID numbers).
Only sanitized clinical concept entities, document metadata, graph topology,
and verification decisions are persisted.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuditedBillLineItem(Base):
    """Persistent copy of reviewed bill line items for historical evidence graph reconstruction."""

    __tablename__ = "audited_bill_line_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audited_bill_id: Mapped[int] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    item_id: Mapped[str] = mapped_column(String(64), nullable=False)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    service_name: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_service_name: Mapped[str] = mapped_column(String(300), index=True, nullable=False)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ClinicalEvidenceDocument(Base):
    """Uploaded or manually entered supporting medical document metadata and extracted entities."""

    __tablename__ = "clinical_evidence_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    audited_bill_id: Mapped[int | None] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    bill_reference: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    document_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(32), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    extraction_status: Mapped[str] = mapped_column(String(40), nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(40), nullable=False)
    ocr_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    extracted_entities_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    clinical_references_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    safe_pages_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    warnings_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)


class EvidenceGraphNode(Base):
    """Persisted node within a bill's NetworkX Clinical Evidence Intelligence Graph."""

    __tablename__ = "evidence_graph_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audited_bill_id: Mapped[int | None] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    bill_reference: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    node_id: Mapped[str] = mapped_column(String(120), nullable=False)
    node_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    label: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    source_document_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pos_x: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    pos_y: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        Index("ix_evidence_nodes_bill_node", "bill_reference", "node_id"),
    )


class EvidenceGraphEdge(Base):
    """Persisted directed relationship between Clinical Evidence Graph nodes."""

    __tablename__ = "evidence_graph_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audited_bill_id: Mapped[int | None] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    bill_reference: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    edge_id: Mapped[str] = mapped_column(String(140), nullable=False)
    source_node_id: Mapped[str] = mapped_column(String(120), nullable=False)
    target_node_id: Mapped[str] = mapped_column(String(120), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    __table_args__ = (
        Index("ix_evidence_edges_bill_edge", "bill_reference", "edge_id"),
    )


class EvidenceVerificationResult(Base):
    """Evidence matching classification and human reviewer decision per hospital bill line item."""

    __tablename__ = "evidence_verification_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    result_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    audited_bill_id: Mapped[int | None] = mapped_column(
        ForeignKey("audited_bills.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    bill_reference: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    item_id: Mapped[str] = mapped_column(String(64), nullable=False)
    service_name: Mapped[str] = mapped_column(String(300), nullable=False)
    billed_quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    billed_total_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    confidence_level: Mapped[str] = mapped_column(String(30), default="medium", nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    matched_sources_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    linked_finding_ids_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    reviewer_decision: Mapped[str] = mapped_column(String(40), index=True, default="pending", nullable=False)
    reviewer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    __table_args__ = (
        Index("ix_evidence_results_bill_item", "bill_reference", "item_id"),
    )
