"""In-memory hospital bill upload validation, PDF text extraction, and OCR fallback.

Privacy guarantee: Uploaded bytes and extracted bill text are processed strictly
in memory and are never written to disk or application logs.
"""

import io
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import pymupdf
import pytesseract
from fastapi import HTTPException, UploadFile, status
from PIL import Image, UnidentifiedImageError

from app.config import get_settings
from app.schemas.bill import (
    BillExtractionResponseSchema,
    ExtractedBillHeaderSchema,
    ExtractedLineItemSchema,
    OcrStatusResponseSchema,
)
from app.utils.bill_parser import parse_bill_text

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
}

_COMMON_TESSERACT_PATHS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR", "tesseract.exe"),
)


def _resolve_tesseract_cmd() -> str | None:
    """Locate Tesseract binary from settings, PATH, or standard install folders."""
    settings = get_settings()
    if settings.tesseract_cmd and Path(settings.tesseract_cmd).is_file():
        return settings.tesseract_cmd

    on_path = shutil.which("tesseract")
    if on_path:
        return on_path

    for candidate in _COMMON_TESSERACT_PATHS:
        if candidate and Path(candidate).is_file():
            return candidate

    return None


def get_ocr_status() -> OcrStatusResponseSchema:
    """Report whether the Tesseract OCR binary is available on this system."""
    tesseract_path = _resolve_tesseract_cmd()
    if tesseract_path:
        pytesseract.pytesseract.tesseract_cmd = tesseract_path
        return OcrStatusResponseSchema(
            ocr_engine="tesseract",
            ocr_available=True,
            detail="Tesseract OCR binary is available for scanned PDFs and images.",
        )
    return OcrStatusResponseSchema(
        ocr_engine="tesseract",
        ocr_available=False,
        detail=(
            "Tesseract OCR binary was not found on this server. Digital PDFs are still "
            "extracted with PyMuPDF; scanned PDFs and images fall back to manual entry."
        ),
    )


def _detect_file_kind(filename: str, content_type: str | None, payload: bytes) -> str:
    """Validate extension, MIME header, and magic bytes; return 'pdf' or 'image'."""
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file extension. Allowed formats: PDF, PNG, JPG, JPEG.",
        )

    normalized_ct = (content_type or "").lower().split(";")[0].strip()
    if normalized_ct and normalized_ct not in ALLOWED_CONTENT_TYPES and normalized_ct != "application/octet-stream":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file MIME type. Allowed formats: PDF, PNG, JPG, JPEG.",
        )

    if ext == ".pdf":
        if not payload.lstrip().startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file does not appear to be a valid PDF document.",
            )
        return "pdf"

    if ext == ".png" and not payload.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file does not appear to be a valid PNG image.",
        )

    if ext in {".jpg", ".jpeg"} and not payload.startswith(b"\xff\xd8\xff"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file does not appear to be a valid JPEG image.",
        )

    return "image"


def _run_tesseract_on_image(image: Image.Image) -> tuple[str | None, str | None]:
    """Run Tesseract OCR on a PIL image, returning (text, error_warning)."""
    tesseract_path = _resolve_tesseract_cmd()
    if not tesseract_path:
        return None, "Tesseract OCR engine is not installed on the server."

    pytesseract.pytesseract.tesseract_cmd = tesseract_path
    try:
        text = pytesseract.image_to_string(image)
        return text, None
    except Exception:
        return None, "Tesseract OCR failed to process the image."


def _extract_page_text_layout_aware(page: pymupdf.Page) -> str:
    """Reconstruct visual rows from PyMuPDF word coordinates so PDF table cells stay aligned."""
    words = page.get_text("words")
    if not words:
        return (page.get_text("text") or "").strip()

    heights = sorted(max(1.0, float(w[3]) - float(w[1])) for w in words)
    median_height = heights[len(heights) // 2]
    y_tolerance = max(4.0, median_height * 0.55)

    # Sort top-to-bottom by vertical midpoint, then left-to-right
    sorted_words = sorted(words, key=lambda w: ((w[1] + w[3]) / 2.0, w[0]))

    row_clusters: list[dict[str, object]] = []
    for word in sorted_words:
        y_mid = (float(word[1]) + float(word[3])) / 2.0
        if row_clusters and abs(y_mid - float(row_clusters[-1]["y_mid"])) <= y_tolerance:
            cluster_words = row_clusters[-1]["words"]
            cluster_words.append(word)
            # Update running vertical midpoint average
            count = len(cluster_words)
            row_clusters[-1]["y_mid"] = (float(row_clusters[-1]["y_mid"]) * (count - 1) + y_mid) / count
        else:
            row_clusters.append({"y_mid": y_mid, "words": [word]})

    lines: list[str] = []
    col_gap_threshold = max(8.0, median_height * 0.75)

    for cluster in row_clusters:
        row_words = sorted(cluster["words"], key=lambda w: float(w[0]))
        parts: list[str] = []
        prev_x1: float | None = None
        for w in row_words:
            x0, x1, text = float(w[0]), float(w[2]), str(w[4])
            if prev_x1 is not None:
                gap = x0 - prev_x1
                parts.append("  " if gap >= col_gap_threshold else " ")
            parts.append(text)
            prev_x1 = x1
        line_str = "".join(parts).strip()
        if line_str:
            lines.append(line_str)

    return "\n".join(lines).strip()


@dataclass
class ExtractedDocumentPagesResult:
    """In-memory multi-page text extraction result shared across bills and clinical documents."""

    file_name: str
    file_type: str
    file_size_bytes: int
    page_count: int
    method: str
    ocr_available: bool
    pages: list[tuple[int, str]]
    combined_text: str
    warnings: list[str]


def _extract_from_pdf(payload: bytes) -> tuple[str, list[tuple[int, str]], int, str, bool, list[str]]:
    """Extract text from PDF pages via PyMuPDF with Tesseract OCR fallback for scanned pages."""
    warnings: list[str] = []
    ocr_info = get_ocr_status()

    try:
        doc = pymupdf.open(stream=payload, filetype="pdf")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not open PDF file. The document may be corrupted or encrypted.",
        ) from exc

    page_count = len(doc)
    if page_count == 0:
        doc.close()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PDF contains zero pages.",
        )

    digital_chunks: list[str] = []
    ocr_chunks: list[str] = []
    pages_out: list[tuple[int, str]] = []
    scanned_pages_without_ocr = 0

    try:
        for page_index in range(page_count):
            page = doc.load_page(page_index)
            page_text = _extract_page_text_layout_aware(page)
            if len(page_text) >= 15:
                digital_chunks.append(page_text)
                pages_out.append((page_index + 1, page_text))
                continue

            # Scanned or image-only PDF page: attempt Tesseract OCR on rendered bitmap
            pix = page.get_pixmap(dpi=220)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            ocr_text, ocr_err = _run_tesseract_on_image(img)
            if ocr_text and ocr_text.strip():
                cleaned = ocr_text.strip()
                ocr_chunks.append(cleaned)
                pages_out.append((page_index + 1, cleaned))
            else:
                scanned_pages_without_ocr += 1
                pages_out.append((page_index + 1, ""))
                if ocr_err and ocr_err not in warnings:
                    warnings.append(ocr_err)
    finally:
        doc.close()

    combined_text = "\n".join([*digital_chunks, *ocr_chunks]).strip()
    if digital_chunks and ocr_chunks:
        method = "pymupdf_and_ocr"
    elif digital_chunks:
        method = "pymupdf"
    elif ocr_chunks:
        method = "tesseract_ocr"
    else:
        method = "manual_fallback"

    if scanned_pages_without_ocr > 0 and not ocr_info.ocr_available:
        warnings.append(
            f"{scanned_pages_without_ocr} page(s) appear to be scanned/image-based and could not be read automatically without Tesseract OCR."
        )

    return combined_text, pages_out, page_count, method, ocr_info.ocr_available, warnings


def _extract_from_image(payload: bytes) -> tuple[str, str, bool, list[str]]:
    """Validate an uploaded image and run Tesseract OCR if available."""
    warnings: list[str] = []
    ocr_info = get_ocr_status()

    try:
        with Image.open(io.BytesIO(payload)) as img:
            img.verify()
        with Image.open(io.BytesIO(payload)) as img_loaded:
            rgb_image = img_loaded.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image could not be decoded. Please upload a valid PNG or JPEG file.",
        ) from exc

    ocr_text, ocr_err = _run_tesseract_on_image(rgb_image)
    if ocr_err:
        warnings.append(ocr_err)
        return "", "manual_fallback", ocr_info.ocr_available, warnings

    if not ocr_text or not ocr_text.strip():
        warnings.append("Tesseract OCR ran but could not detect readable text in the image.")
        return "", "tesseract_ocr", ocr_info.ocr_available, warnings

    return ocr_text.strip(), "tesseract_ocr", ocr_info.ocr_available, warnings


async def extract_document_pages_in_memory(file: UploadFile) -> ExtractedDocumentPagesResult:
    """Validate an uploaded PDF/image and extract page-level text strictly in memory."""
    settings = get_settings()
    filename = Path(file.filename or "document").name

    payload = await file.read()
    file_size = len(payload)

    if file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if file_size > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds the maximum allowed size of {settings.max_upload_size_mb} MB.",
        )

    file_kind = _detect_file_kind(filename, file.content_type, payload)

    if file_kind == "pdf":
        raw_text, pages, page_count, method, ocr_available, warnings = _extract_from_pdf(payload)
    else:
        raw_text, method, ocr_available, warnings = _extract_from_image(payload)
        page_count = 1
        pages = [(1, raw_text)] if raw_text else [(1, "")]

    return ExtractedDocumentPagesResult(
        file_name=filename,
        file_type=file_kind,
        file_size_bytes=file_size,
        page_count=page_count,
        method=method,
        ocr_available=ocr_available,
        pages=pages,
        combined_text=raw_text,
        warnings=warnings,
    )


async def process_uploaded_bill(file: UploadFile) -> BillExtractionResponseSchema:
    """Validate uploaded bill file and extract structured fields in memory."""
    extracted = await extract_document_pages_in_memory(file)
    file_kind = extracted.file_type
    filename = extracted.file_name
    file_size = extracted.file_size_bytes
    page_count = extracted.page_count
    raw_text = extracted.combined_text
    method = extracted.method
    ocr_available = extracted.ocr_available
    warnings = extracted.warnings

    parsed = parse_bill_text(raw_text)

    if method == "manual_fallback" and not ocr_available:
        extraction_status = "ocr_unavailable"
        extraction_message = (
            "Automatic OCR is unavailable because Tesseract OCR is not installed on the server. "
            "No text was fabricated—please enter or verify the bill fields manually below."
        )
    elif not raw_text:
        extraction_status = "failed"
        extraction_message = (
            "No readable text could be extracted from the uploaded document. "
            "Please review warnings and enter bill details manually."
        )
    elif parsed.unreadable_fields:
        extraction_status = "partial"
        extraction_message = (
            f"Text extracted via {method.replace('_', ' ')}, but {len(parsed.unreadable_fields)} field group(s) "
            "could not be reliably identified. Review and fill missing fields below."
        )
    else:
        extraction_status = "extracted"
        extraction_message = (
            f"Bill fields extracted via {method.replace('_', ' ')}. Please review and confirm accuracy before proceeding."
        )

    return BillExtractionResponseSchema(
        file_name=filename,
        file_type=file_kind,
        file_size_bytes=file_size,
        page_count=page_count,
        extraction_status=extraction_status,
        extraction_method=method,
        ocr_available=ocr_available,
        extraction_message=extraction_message,
        header=ExtractedBillHeaderSchema(
            hospital_name=parsed.hospital_name,
            bill_number=parsed.bill_number,
            bill_date=parsed.bill_date,
            total_amount=parsed.total_amount,
        ),
        line_items=[
            ExtractedLineItemSchema(
                item_id=item.item_id,
                service_name=item.service_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                total_amount=item.total_amount,
                unreadable_fields=item.unreadable_fields,
            )
            for item in parsed.line_items
        ],
        unreadable_fields=parsed.unreadable_fields,
        warnings=warnings,
    )
