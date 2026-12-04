"""clinical_evidence_graph

Revision ID: 0002_clinical_evidence_graph
Revises: 0001_initial_schema
Create Date: 2026-12-02 21:00:00.000000

Additive-only migration for Innovation 1: Clinical Evidence Intelligence Graph.
Preserves all existing Task 8 tables (audited_bills, audit_findings,
reviewer_decisions, insurance_evaluations, dispute_letters) and existing rows.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0002_clinical_evidence_graph"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create additive tables for clinical evidence documents, graph topology, verification results, and reviewed line items."""
    op.create_table(
        "audited_bill_line_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("audited_bill_id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.String(length=64), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("service_name", sa.String(length=300), nullable=False),
        sa.Column("normalized_service_name", sa.String(length=300), nullable=False),
        sa.Column("quantity", sa.Float(), nullable=True),
        sa.Column("unit_price", sa.Float(), nullable=True),
        sa.Column("total_amount", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audited_bill_id"], ["audited_bills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_audited_bill_line_items_audited_bill_id"),
        "audited_bill_line_items",
        ["audited_bill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_audited_bill_line_items_normalized_service_name"),
        "audited_bill_line_items",
        ["normalized_service_name"],
        unique=False,
    )

    op.create_table(
        "clinical_evidence_documents",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("document_id", sa.String(length=32), nullable=False),
        sa.Column("audited_bill_id", sa.Integer(), nullable=True),
        sa.Column("bill_reference", sa.String(length=64), nullable=False),
        sa.Column("document_type", sa.String(length=64), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_type", sa.String(length=32), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("extraction_status", sa.String(length=40), nullable=False),
        sa.Column("extraction_method", sa.String(length=40), nullable=False),
        sa.Column("ocr_available", sa.Boolean(), nullable=False),
        sa.Column("extracted_entities_json", sa.JSON(), nullable=False),
        sa.Column("clinical_references_json", sa.JSON(), nullable=False),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audited_bill_id"], ["audited_bills.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_clinical_evidence_documents_audited_bill_id"),
        "clinical_evidence_documents",
        ["audited_bill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_clinical_evidence_documents_bill_reference"),
        "clinical_evidence_documents",
        ["bill_reference"],
        unique=False,
    )
    op.create_index(
        op.f("ix_clinical_evidence_documents_created_at"),
        "clinical_evidence_documents",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_clinical_evidence_documents_document_id"),
        "clinical_evidence_documents",
        ["document_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_clinical_evidence_documents_document_type"),
        "clinical_evidence_documents",
        ["document_type"],
        unique=False,
    )

    op.create_table(
        "evidence_graph_nodes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("audited_bill_id", sa.Integer(), nullable=True),
        sa.Column("bill_reference", sa.String(length=64), nullable=False),
        sa.Column("node_id", sa.String(length=120), nullable=False),
        sa.Column("node_type", sa.String(length=50), nullable=False),
        sa.Column("label", sa.String(length=300), nullable=False),
        sa.Column("normalized_key", sa.String(length=300), nullable=True),
        sa.Column("source_document_id", sa.String(length=32), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("pos_x", sa.Float(), nullable=False),
        sa.Column("pos_y", sa.Float(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audited_bill_id"], ["audited_bills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_evidence_graph_nodes_audited_bill_id"),
        "evidence_graph_nodes",
        ["audited_bill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_graph_nodes_bill_reference"),
        "evidence_graph_nodes",
        ["bill_reference"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_graph_nodes_node_type"),
        "evidence_graph_nodes",
        ["node_type"],
        unique=False,
    )
    op.create_index(
        "ix_evidence_nodes_bill_node",
        "evidence_graph_nodes",
        ["bill_reference", "node_id"],
        unique=False,
    )

    op.create_table(
        "evidence_graph_edges",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("audited_bill_id", sa.Integer(), nullable=True),
        sa.Column("bill_reference", sa.String(length=64), nullable=False),
        sa.Column("edge_id", sa.String(length=140), nullable=False),
        sa.Column("source_node_id", sa.String(length=120), nullable=False),
        sa.Column("target_node_id", sa.String(length=120), nullable=False),
        sa.Column("relationship_type", sa.String(length=64), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audited_bill_id"], ["audited_bills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_evidence_graph_edges_audited_bill_id"),
        "evidence_graph_edges",
        ["audited_bill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_graph_edges_bill_reference"),
        "evidence_graph_edges",
        ["bill_reference"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_graph_edges_relationship_type"),
        "evidence_graph_edges",
        ["relationship_type"],
        unique=False,
    )
    op.create_index(
        "ix_evidence_edges_bill_edge",
        "evidence_graph_edges",
        ["bill_reference", "edge_id"],
        unique=False,
    )

    op.create_table(
        "evidence_verification_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("result_id", sa.String(length=32), nullable=False),
        sa.Column("audited_bill_id", sa.Integer(), nullable=True),
        sa.Column("bill_reference", sa.String(length=64), nullable=False),
        sa.Column("item_id", sa.String(length=64), nullable=False),
        sa.Column("service_name", sa.String(length=300), nullable=False),
        sa.Column("billed_quantity", sa.Float(), nullable=True),
        sa.Column("billed_total_amount", sa.Float(), nullable=True),
        sa.Column("classification", sa.String(length=50), nullable=False),
        sa.Column("confidence_level", sa.String(length=30), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("matched_sources_json", sa.JSON(), nullable=False),
        sa.Column("linked_finding_ids_json", sa.JSON(), nullable=False),
        sa.Column("reviewer_decision", sa.String(length=40), nullable=False),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audited_bill_id"], ["audited_bills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_evidence_verification_results_audited_bill_id"),
        "evidence_verification_results",
        ["audited_bill_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_verification_results_bill_reference"),
        "evidence_verification_results",
        ["bill_reference"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_verification_results_classification"),
        "evidence_verification_results",
        ["classification"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_verification_results_result_id"),
        "evidence_verification_results",
        ["result_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_evidence_verification_results_reviewer_decision"),
        "evidence_verification_results",
        ["reviewer_decision"],
        unique=False,
    )
    op.create_index(
        "ix_evidence_results_bill_item",
        "evidence_verification_results",
        ["bill_reference", "item_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop only the additive Clinical Evidence Graph tables."""
    op.drop_index("ix_evidence_results_bill_item", table_name="evidence_verification_results")
    op.drop_index(op.f("ix_evidence_verification_results_reviewer_decision"), table_name="evidence_verification_results")
    op.drop_index(op.f("ix_evidence_verification_results_result_id"), table_name="evidence_verification_results")
    op.drop_index(op.f("ix_evidence_verification_results_classification"), table_name="evidence_verification_results")
    op.drop_index(op.f("ix_evidence_verification_results_bill_reference"), table_name="evidence_verification_results")
    op.drop_index(op.f("ix_evidence_verification_results_audited_bill_id"), table_name="evidence_verification_results")
    op.drop_table("evidence_verification_results")

    op.drop_index("ix_evidence_edges_bill_edge", table_name="evidence_graph_edges")
    op.drop_index(op.f("ix_evidence_graph_edges_relationship_type"), table_name="evidence_graph_edges")
    op.drop_index(op.f("ix_evidence_graph_edges_bill_reference"), table_name="evidence_graph_edges")
    op.drop_index(op.f("ix_evidence_graph_edges_audited_bill_id"), table_name="evidence_graph_edges")
    op.drop_table("evidence_graph_edges")

    op.drop_index("ix_evidence_nodes_bill_node", table_name="evidence_graph_nodes")
    op.drop_index(op.f("ix_evidence_graph_nodes_node_type"), table_name="evidence_graph_nodes")
    op.drop_index(op.f("ix_evidence_graph_nodes_bill_reference"), table_name="evidence_graph_nodes")
    op.drop_index(op.f("ix_evidence_graph_nodes_audited_bill_id"), table_name="evidence_graph_nodes")
    op.drop_table("evidence_graph_nodes")

    op.drop_index(op.f("ix_clinical_evidence_documents_document_type"), table_name="clinical_evidence_documents")
    op.drop_index(op.f("ix_clinical_evidence_documents_document_id"), table_name="clinical_evidence_documents")
    op.drop_index(op.f("ix_clinical_evidence_documents_created_at"), table_name="clinical_evidence_documents")
    op.drop_index(op.f("ix_clinical_evidence_documents_bill_reference"), table_name="clinical_evidence_documents")
    op.drop_index(op.f("ix_clinical_evidence_documents_audited_bill_id"), table_name="clinical_evidence_documents")
    op.drop_table("clinical_evidence_documents")

    op.drop_index(op.f("ix_audited_bill_line_items_normalized_service_name"), table_name="audited_bill_line_items")
    op.drop_index(op.f("ix_audited_bill_line_items_audited_bill_id"), table_name="audited_bill_line_items")
    op.drop_table("audited_bill_line_items")
