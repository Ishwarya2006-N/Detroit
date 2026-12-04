"""API endpoints for Hospital Bill Dispute Letter Generation (Task 6 & Task 8 DB-backed)."""

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.dispute import (
    DisputeApproveRequestSchema,
    DisputeGenerateRequestSchema,
    DisputeLetterRecordSchema,
    DisputeLetterUpdateSchema,
)
from app.services.dispute_service import (
    approve_dispute_letter,
    generate_dispute_letter,
    get_dispute_letter,
    update_dispute_letter,
)
from app.utils.dispute_pdf import render_dispute_letter_pdf

router = APIRouter(prefix="/disputes", tags=["Disputes"])


@router.post(
    "/generate",
    response_model=DisputeLetterRecordSchema,
    summary="Generate a structured hospital bill dispute letter draft",
)
async def create_dispute_letter(
    payload: DisputeGenerateRequestSchema,
    db: Session = Depends(get_db),
) -> DisputeLetterRecordSchema:
    """Generate and persist a Draft dispute letter using reviewed audit and insurance data."""
    return generate_dispute_letter(payload, db=db)


@router.get(
    "/{dispute_id}",
    response_model=DisputeLetterRecordSchema,
    summary="Get a generated dispute letter",
)
async def fetch_dispute_letter(
    dispute_id: str,
    db: Session = Depends(get_db),
) -> DisputeLetterRecordSchema:
    """Retrieve a persisted dispute letter draft or approved record."""
    return get_dispute_letter(dispute_id, db=db)


@router.put(
    "/{dispute_id}",
    response_model=DisputeLetterRecordSchema,
    summary="Edit a Draft dispute letter before approval",
)
async def edit_dispute_letter(
    dispute_id: str,
    payload: DisputeLetterUpdateSchema,
    db: Session = Depends(get_db),
) -> DisputeLetterRecordSchema:
    """Update recipient, subject, body, or disputed items on a Draft letter."""
    return update_dispute_letter(dispute_id, payload, db=db)


@router.post(
    "/{dispute_id}/approve",
    response_model=DisputeLetterRecordSchema,
    summary="Approve a dispute letter",
)
async def approve_dispute(
    dispute_id: str,
    payload: DisputeApproveRequestSchema | None = None,
    db: Session = Depends(get_db),
) -> DisputeLetterRecordSchema:
    """Transition a Draft dispute letter to Approved."""
    return approve_dispute_letter(dispute_id, payload, db=db)


@router.get(
    "/{dispute_id}/download",
    summary="Download formatted dispute letter PDF",
)
async def download_dispute_pdf(
    dispute_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Render and return the dispute letter as an A4 PDF with INR formatting and page numbers."""
    record = get_dispute_letter(dispute_id, db=db)
    pdf_bytes = render_dispute_letter_pdf(record)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="MediAudit_Dispute_{record.dispute_id}.pdf"'
        },
    )
