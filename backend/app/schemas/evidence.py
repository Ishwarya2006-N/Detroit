"""Pydantic schemas for Innovation 1: Clinical Evidence Intelligence Graph."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.audit import (
    AuditBillHeaderInputSchema,
    AuditFindingSchema,
    AuditLineItemInputSchema,
)

EvidenceDocumentType = Literal[
    "hospital_bill",
    "doctor_prescription",
    "laboratory_report",
    "discharge_summary",
    "medical_procedure_record",
]

ClinicalEntityCategory = Literal[
    "test",
    "medicine",
    "procedure",
    "clinical_reference",
]

EvidenceClassification = Literal[
    "Evidence Matched",
    "Supporting Evidence Missing",
    "Conflicting Information",
    "Needs Human Review",
]

EvidenceReviewerDecision = Literal[
    "pending",
    "confirmed",
    "dismissed",
    "additional_evidence_requested",
]


class ExtractedClinicalEntitySchema(BaseModel):
    """Structured clinical entity extracted from a supporting document without PII."""

    entity_id: str
    category: ClinicalEntityCategory
    name: str
    normalized_name: str
    quantity: float | None = None
    unit: str | None = None
    date: str | None = None
    clinical_reference: str | None = None
    conflict_markers: list[str] = Field(default_factory=list)
    source_document_id: str
    source_document_name: str
    document_type: EvidenceDocumentType
    page_number: int = 1
    line_excerpt: str = ""


class ClinicalReferenceNoteSchema(BaseModel):
    """Sanitized clinical reference excerpt with document and page attribution."""

    reference_id: str
    document_id: str
    document_name: str
    document_type: EvidenceDocumentType
    page_number: int = 1
    date: str | None = None
    summary: str


class DocumentPagePreviewSchema(BaseModel):
    """Safely scrubbed extracted page text for read-only source inspection."""

    page_number: int = 1
    safe_text: str = ""
    has_readable_text: bool = False
    is_reconstructed_from_entities: bool = False


class ClinicalDocumentResponseSchema(BaseModel):
    """Response payload for POST /api/evidence/upload and document listings."""

    document_id: str
    bill_id: str
    document_type: EvidenceDocumentType
    file_name: str
    file_type: str
    file_size_bytes: int
    page_count: int = 1
    extraction_status: str
    extraction_method: str
    ocr_available: bool
    extraction_message: str
    tests: list[ExtractedClinicalEntitySchema] = Field(default_factory=list)
    medicines: list[ExtractedClinicalEntitySchema] = Field(default_factory=list)
    procedures: list[ExtractedClinicalEntitySchema] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)
    quantities: list[dict] = Field(default_factory=list)
    clinical_references: list[ClinicalReferenceNoteSchema] = Field(default_factory=list)
    pages: list[DocumentPagePreviewSchema] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime


class ClinicalDocumentPreviewResponseSchema(ClinicalDocumentResponseSchema):
    """Detailed read-only preview payload returned by GET /api/evidence/documents/{document_id}."""

    requested_page: int | None = None
    privacy_notice: str


class EvidenceSourceMatchSchema(BaseModel):
    """Evidence attribution linking a billed line item to an extracted clinical entity."""

    document_id: str
    document_type: EvidenceDocumentType
    file_name: str
    page_number: int = 1
    entity_id: str | None = None
    entity_category: str
    entity_name: str
    extracted_quantity: float | None = None
    extracted_date: str | None = None
    clinical_reference: str | None = None
    match_type: Literal["exact", "synonym", "partial", "conflict"]
    conflict_reason: str | None = None


class EvidenceVerificationItemSchema(BaseModel):
    """Verification outcome and reviewer action state for a single hospital bill item."""

    result_id: str
    item_id: str
    service_name: str
    billed_quantity: float | None = None
    billed_total_amount: float | None = None
    classification: EvidenceClassification
    confidence_level: Literal["high", "medium", "low"]
    explanation: str
    matched_sources: list[EvidenceSourceMatchSchema] = Field(default_factory=list)
    linked_finding_ids: list[str] = Field(default_factory=list)
    reviewer_decision: EvidenceReviewerDecision = "pending"
    reviewer_note: str | None = None
    decided_at: datetime | None = None


class MissingDocumentAlertSchema(BaseModel):
    """Advisory alert when billed item categories lack corresponding clinical document types."""

    alert_id: str
    severity: Literal["info", "warning"]
    missing_document_type: str
    affected_items: list[str] = Field(default_factory=list)
    message: str


class EvidenceGraphNodeSchema(BaseModel):
    """Serializable node from the NetworkX Clinical Evidence Intelligence Graph."""

    node_id: str
    node_type: Literal[
        "document",
        "clinical_evidence",
        "test",
        "medicine",
        "procedure",
        "bill_item",
        "audit_finding",
    ]
    label: str
    normalized_key: str | None = None
    source_document_id: str | None = None
    page_number: int | None = None
    pos_x: float = 0.0
    pos_y: float = 0.0
    metadata: dict = Field(default_factory=dict)


class EvidenceGraphEdgeSchema(BaseModel):
    """Serializable directed edge from the NetworkX Clinical Evidence Intelligence Graph."""

    edge_id: str
    source_node_id: str
    target_node_id: str
    relationship_type: str
    weight: float = 1.0
    metadata: dict = Field(default_factory=dict)


class EvidenceGraphMetricsSchema(BaseModel):
    """Graph topology summary computed from NetworkX."""

    total_nodes: int = 0
    total_edges: int = 0
    weakly_connected_components: int = 0
    node_type_counts: dict[str, int] = Field(default_factory=dict)
    relationship_counts: dict[str, int] = Field(default_factory=dict)
    corroborated_bill_items: int = 0
    uncorroborated_bill_items: int = 0


class EvidenceGraphResponseSchema(BaseModel):
    """Response payload for GET /api/evidence/graph/{bill_id}."""

    bill_id: str
    graph_engine: str = "networkx"
    disclaimer: str
    metrics: EvidenceGraphMetricsSchema
    nodes: list[EvidenceGraphNodeSchema] = Field(default_factory=list)
    edges: list[EvidenceGraphEdgeSchema] = Field(default_factory=list)


class EvidenceSummaryCountsSchema(BaseModel):
    """Aggregate counts across the 4 evidence classifications and reviewer actions."""

    total_bill_items: int = 0
    evidence_matched_count: int = 0
    supporting_evidence_missing_count: int = 0
    conflicting_information_count: int = 0
    needs_human_review_count: int = 0
    reviewer_pending_count: int = 0
    reviewer_confirmed_count: int = 0
    reviewer_dismissed_count: int = 0
    reviewer_additional_requested_count: int = 0


class EvidenceAnalyzeRequestSchema(BaseModel):
    """Request payload for POST /api/evidence/analyze."""

    bill_id: str = Field(..., min_length=1, max_length=64)
    document_ids: list[str] | None = None
    header: AuditBillHeaderInputSchema | None = None
    line_items: list[AuditLineItemInputSchema] | None = None
    findings: list[AuditFindingSchema] | None = None


class EvidenceResultsResponseSchema(BaseModel):
    """Response payload for POST /api/evidence/analyze and GET /api/evidence/results/{bill_id}."""

    bill_id: str
    currency: str = "INR"
    currency_symbol: str = "₹"
    disclaimer: str
    documents: list[ClinicalDocumentResponseSchema] = Field(default_factory=list)
    summary: EvidenceSummaryCountsSchema
    missing_document_alerts: list[MissingDocumentAlertSchema] = Field(default_factory=list)
    results: list[EvidenceVerificationItemSchema] = Field(default_factory=list)
    graph: EvidenceGraphResponseSchema


class EvidenceReviewItemUpdateSchema(BaseModel):
    """Single human reviewer action on an evidence verification result."""

    result_id: str = Field(..., min_length=1, max_length=64)
    reviewer_decision: EvidenceReviewerDecision
    reviewer_note: str | None = Field(default=None, max_length=1000)


class EvidenceReviewRequestSchema(BaseModel):
    """Batch or single reviewer decision update for a bill's clinical evidence verification."""

    updates: list[EvidenceReviewItemUpdateSchema] = Field(..., min_length=1)
