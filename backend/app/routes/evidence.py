"""API endpoints for Innovation 1: Clinical Evidence Intelligence Graph."""

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.evidence import (
    ClinicalDocumentPreviewResponseSchema,
    ClinicalDocumentResponseSchema,
    EvidenceAnalyzeRequestSchema,
    EvidenceDocumentType,
    EvidenceGraphResponseSchema,
    EvidenceResultsResponseSchema,
    EvidenceReviewRequestSchema,
)
from app.services.evidence_graph_service import (
    analyze_evidence_for_bill,
    apply_evidence_review_actions,
    get_evidence_document_preview,
    get_evidence_graph,
    get_evidence_results,
    upload_and_extract_clinical_document,
)

router = APIRouter(prefix="/evidence", tags=["Clinical Evidence"])


@router.post(
    "/upload",
    response_model=ClinicalDocumentResponseSchema,
    summary="Upload or enter supporting medical document for clinical extraction",
)
async def upload_clinical_evidence_document(
    document_type: EvidenceDocumentType = Form(...),
    bill_id: str | None = Form(default=None),
    manual_text: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
) -> ClinicalDocumentResponseSchema:
    """Validate and extract non-PII clinical tests, medicines, procedures, dates, and quantities."""
    return await upload_and_extract_clinical_document(
        document_type=document_type,
        bill_id=bill_id,
        file=file,
        manual_text=manual_text,
        db=db,
    )


@router.post(
    "/analyze",
    response_model=EvidenceResultsResponseSchema,
    summary="Match clinical evidence against bill items and build NetworkX graph",
)
async def analyze_clinical_evidence(
    payload: EvidenceAnalyzeRequestSchema,
    db: Session = Depends(get_db),
) -> EvidenceResultsResponseSchema:
    """Compare extracted clinical evidence against reviewed hospital bill items and persist graph."""
    return analyze_evidence_for_bill(payload, db=db)


@router.get(
    "/graph/{bill_id}",
    response_model=EvidenceGraphResponseSchema,
    summary="Get persisted Clinical Evidence Intelligence Graph for a bill",
)
async def fetch_evidence_graph(
    bill_id: str,
    db: Session = Depends(get_db),
) -> EvidenceGraphResponseSchema:
    """Return NetworkX-constructed nodes, edges, and metrics for a bill."""
    return get_evidence_graph(bill_id, db=db)


@router.get(
    "/results/{bill_id}",
    response_model=EvidenceResultsResponseSchema,
    summary="Get clinical evidence verification results and document list for a bill",
)
async def fetch_evidence_results(
    bill_id: str,
    db: Session = Depends(get_db),
) -> EvidenceResultsResponseSchema:
    """Return persisted verification classifications, alerts, source matches, and reviewer decisions."""
    return get_evidence_results(bill_id, db=db)


@router.post(
    "/results/{bill_id}/review",
    response_model=EvidenceResultsResponseSchema,
    summary="Confirm, dismiss, or request additional evidence on verification items",
)
async def submit_evidence_review(
    bill_id: str,
    payload: EvidenceReviewRequestSchema,
    db: Session = Depends(get_db),
) -> EvidenceResultsResponseSchema:
    """Persist human reviewer actions for clinical evidence verification items."""
    return apply_evidence_review_actions(bill_id, payload, db=db)


@router.get(
    "/documents/{document_id}",
    response_model=ClinicalDocumentPreviewResponseSchema,
    summary="Inspect a safely stored clinical evidence document and its page text",
)
async def fetch_evidence_document_preview(
    document_id: str,
    page: int | None = Query(default=None, ge=1, description="Optional 1-indexed page number to focus"),
    db: Session = Depends(get_db),
) -> ClinicalDocumentPreviewResponseSchema:
    """Return document metadata, extracted entities, and PII-scrubbed extracted page text."""
    return get_evidence_document_preview(document_id, page=page, db=db)
