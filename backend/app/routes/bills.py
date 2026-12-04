"""API endpoints for hospital bill upload and OCR extraction."""

from fastapi import APIRouter, File, UploadFile

from app.schemas.bill import BillExtractionResponseSchema, OcrStatusResponseSchema
from app.services.extraction_service import get_ocr_status, process_uploaded_bill

router = APIRouter(prefix="/bills", tags=["Bills"])


@router.get("/ocr-status", response_model=OcrStatusResponseSchema, summary="Check OCR engine availability")
async def ocr_status() -> OcrStatusResponseSchema:
    """Return whether Tesseract OCR is available on the backend server."""
    return get_ocr_status()


@router.post(
    "/upload",
    response_model=BillExtractionResponseSchema,
    summary="Upload a hospital bill and extract structured fields",
)
async def upload_hospital_bill(
    file: UploadFile = File(..., description="Hospital bill file (PDF, PNG, JPG, JPEG, max 20 MB)"),
) -> BillExtractionResponseSchema:
    """Validate uploaded bill and extract text/fields using PyMuPDF and Tesseract OCR fallback."""
    return await process_uploaded_bill(file)
