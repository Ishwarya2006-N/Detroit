"""Pydantic schemas for hospital bill upload and OCR extraction."""

from typing import Literal
from pydantic import BaseModel, Field

ExtractionStatus = Literal[
    "extracted",
    "partial",
    "ocr_unavailable",
    "failed",
]

ExtractionMethod = Literal[
    "pymupdf",
    "tesseract_ocr",
    "pymupdf_and_ocr",
    "manual_fallback",
]


class ExtractedLineItemSchema(BaseModel):
    """Single extracted medicine or service line item from a hospital bill."""

    item_id: str
    service_name: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    total_amount: float | None = None
    unreadable_fields: list[str] = Field(default_factory=list)


class ExtractedBillHeaderSchema(BaseModel):
    """Top-level metadata fields extracted from a hospital bill."""

    hospital_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    total_amount: float | None = None


class BillExtractionResponseSchema(BaseModel):
    """Response payload for POST /api/bills/upload."""

    file_name: str
    file_type: str
    file_size_bytes: int
    page_count: int | None = None
    extraction_status: ExtractionStatus
    extraction_method: ExtractionMethod
    ocr_available: bool
    extraction_message: str
    header: ExtractedBillHeaderSchema
    line_items: list[ExtractedLineItemSchema] = Field(default_factory=list)
    unreadable_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class OcrStatusResponseSchema(BaseModel):
    """OCR engine availability status."""

    ocr_engine: str
    ocr_available: bool
    detail: str
