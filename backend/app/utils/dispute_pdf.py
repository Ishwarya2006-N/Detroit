"""PDF generator for MediAudit AI Hospital Bill Dispute Letters using PyMuPDF."""

import textwrap
from pathlib import Path

import pymupdf

from app.schemas.dispute import DisputeLetterRecordSchema
from app.services.audit_service import format_inr

_PAGE_WIDTH = 595.0
_PAGE_HEIGHT = 842.0
_MARGIN_X = 48.0
_MARGIN_TOP = 50.0
_MARGIN_BOTTOM = 54.0
_CONTENT_WIDTH = _PAGE_WIDTH - (2 * _MARGIN_X)

_REGULAR_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)

_BOLD_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)

_CATEGORY_DISPLAY = {
    "duplicate_charge": "Duplicate Charge",
    "unusual_price": "Unusual Price",
    "excess_quantity": "Excess Quantity",
    "non_covered_item": "Non-Covered Item",
}


def _find_font_file(candidates: tuple[str, ...]) -> str | None:
    for path in candidates:
        if Path(path).is_file():
            return path
    return None


def _safe_text(text: str, supports_unicode: bool) -> str:
    if supports_unicode:
        return text
    return text.replace("₹", "Rs. ").replace("—", "-").replace("–", "-")


def _wrap_paragraph(text: str, max_chars: int) -> list[str]:
    if not text.strip():
        return [""]
    wrapped: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.rstrip()
        if not stripped:
            wrapped.append("")
        else:
            wrapped.extend(
                textwrap.wrap(
                    stripped,
                    width=max_chars,
                    break_long_words=True,
                    break_on_hyphens=False,
                )
            )
    return wrapped


def render_dispute_letter_pdf(record: DisputeLetterRecordSchema) -> bytes:
    """Render a professional, readable PDF for a dispute letter with INR formatting and page numbers."""
    regular_font_path = _find_font_file(_REGULAR_FONT_CANDIDATES)
    bold_font_path = _find_font_file(_BOLD_FONT_CANDIDATES) or regular_font_path
    supports_unicode = regular_font_path is not None

    font_reg = "regfont" if supports_unicode else "helv"
    font_bold = "boldfont" if supports_unicode else "hebo"

    doc = pymupdf.open()

    def new_page() -> pymupdf.Page:
        page = doc.new_page(width=_PAGE_WIDTH, height=_PAGE_HEIGHT)
        if supports_unicode and regular_font_path:
            page.insert_font(fontname=font_reg, fontfile=regular_font_path)
            page.insert_font(fontname=font_bold, fontfile=bold_font_path or regular_font_path)
        return page

    page = new_page()
    y = _MARGIN_TOP

    def ensure_space(needed_height: float) -> None:
        nonlocal page, y
        if y + needed_height > _PAGE_HEIGHT - _MARGIN_BOTTOM:
            page = new_page()
            y = _MARGIN_TOP

    def draw_text_line(
        text: str,
        x: float = _MARGIN_X,
        size: float = 10.0,
        bold: bool = False,
        color: tuple[float, float, float] = (0.06, 0.12, 0.22),
        line_gap: float = 14.5,
    ) -> None:
        nonlocal y
        ensure_space(line_gap)
        page.insert_text(
            (x, y),
            _safe_text(text, supports_unicode),
            fontname=font_bold if bold else font_reg,
            fontsize=size,
            color=color,
        )
        y += line_gap

    # 1. Document Header
    draw_text_line("MEDI-AUDIT AI — HOSPITAL BILL REVIEW REQUEST", size=12.5, bold=True, line_gap=18)
    draw_text_line(
        f"Reference: {record.dispute_id}   |   Status: {record.status}   |   Date: {record.letter_date}",
        size=9.0,
        color=(0.35, 0.42, 0.52),
        line_gap=14,
    )
    page.draw_line(
        pymupdf.Point(_MARGIN_X, y - 4),
        pymupdf.Point(_PAGE_WIDTH - _MARGIN_X, y - 4),
        color=(0.8, 0.85, 0.9),
        width=0.8,
    )
    y += 10

    # 2. Recipient & Subject Block
    draw_text_line("To:", size=9.5, bold=True, line_gap=13)
    for line in _wrap_paragraph(record.recipient, 86):
        draw_text_line(line, size=10.0, line_gap=14)
    y += 6

    draw_text_line(f"Subject: {record.subject}", size=10.5, bold=True, line_gap=16)
    y += 6

    # 3. Letter Body
    for line in _wrap_paragraph(record.letter_body, 88):
        if line == "":
            y += 7
        else:
            draw_text_line(line, size=9.8, color=(0.1, 0.14, 0.2), line_gap=13.8)

    # 4. Structured Item-Wise Disputed Charges Table
    if record.disputed_items:
        y += 12
        ensure_space(56)
        draw_text_line("Item-Wise Disputed Charges Summary", size=11.0, bold=True, line_gap=16)

        col_widths = [24.0, 125.0, 82.0, 72.0, 72.0, 124.0]
        col_headers = ["#", "Service / Medicine", "Category", "Original", "Disputed", "Review Reason"]

        def draw_table_header() -> None:
            nonlocal y
            header_rect = pymupdf.Rect(_MARGIN_X, y, _PAGE_WIDTH - _MARGIN_X, y + 22)
            page.draw_rect(header_rect, color=(0.04, 0.12, 0.23), fill=(0.04, 0.12, 0.23))
            cx = _MARGIN_X + 4
            for h_idx, h_text in enumerate(col_headers):
                page.insert_text(
                    (cx, y + 14.5),
                    _safe_text(h_text, supports_unicode),
                    fontname=font_bold,
                    fontsize=8.2,
                    color=(1, 1, 1),
                )
                cx += col_widths[h_idx]
            y += 22

        draw_table_header()

        for idx, item in enumerate(record.disputed_items, start=1):
            cat_label = _CATEGORY_DISPLAY.get(item.issue_category, item.issue_category.replace("_", " ").title())
            name_lines = textwrap.wrap(item.service_name, width=22, break_long_words=True) or ["-"]
            reason_lines = textwrap.wrap(item.reason, width=24, break_long_words=True) or ["-"]
            max_lines = max(len(name_lines), len(reason_lines), 1)
            row_height = max(22.0, max_lines * 10.5 + 8.0)

            if y + row_height > _PAGE_HEIGHT - _MARGIN_BOTTOM - 26:
                page = new_page()
                y = _MARGIN_TOP
                draw_table_header()

            row_rect = pymupdf.Rect(_MARGIN_X, y, _PAGE_WIDTH - _MARGIN_X, y + row_height)
            fill_color = (0.97, 0.99, 1.0) if idx % 2 == 0 else (1.0, 1.0, 1.0)
            page.draw_rect(row_rect, color=(0.82, 0.87, 0.92), fill=fill_color, width=0.5)

            orig_str = format_inr(item.original_amount)
            disp_str = format_inr(item.disputed_amount)

            cx = _MARGIN_X + 4
            page.insert_text((cx, y + 13), str(idx), fontname=font_reg, fontsize=8.0, color=(0.2, 0.25, 0.35))
            cx += col_widths[0]

            for l_idx, n_line in enumerate(name_lines):
                page.insert_text(
                    (cx, y + 13 + l_idx * 10.5),
                    _safe_text(n_line, supports_unicode),
                    fontname=font_bold,
                    fontsize=8.0,
                    color=(0.06, 0.12, 0.22),
                )
            cx += col_widths[1]

            page.insert_text(
                (cx, y + 13),
                _safe_text(cat_label, supports_unicode),
                fontname=font_reg,
                fontsize=7.8,
                color=(0.2, 0.28, 0.38),
            )
            cx += col_widths[2]

            page.insert_text(
                (cx, y + 13),
                _safe_text(orig_str, supports_unicode),
                fontname=font_reg,
                fontsize=8.0,
                color=(0.1, 0.14, 0.2),
            )
            cx += col_widths[3]

            page.insert_text(
                (cx, y + 13),
                _safe_text(disp_str, supports_unicode),
                fontname=font_bold,
                fontsize=8.0,
                color=(0.05, 0.46, 0.43),
            )
            cx += col_widths[4]

            for l_idx, r_line in enumerate(reason_lines):
                page.insert_text(
                    (cx, y + 13 + l_idx * 10.5),
                    _safe_text(r_line, supports_unicode),
                    fontname=font_reg,
                    fontsize=7.6,
                    color=(0.25, 0.32, 0.42),
                )

            y += row_height

        # Total Requested Row
        ensure_space(28)
        total_rect = pymupdf.Rect(_MARGIN_X, y, _PAGE_WIDTH - _MARGIN_X, y + 24)
        page.draw_rect(total_rect, color=(0.72, 0.85, 0.96), fill=(0.94, 0.98, 1.0), width=0.7)
        page.insert_text(
            (_MARGIN_X + 6, y + 15.5),
            _safe_text(
                f"Total Amount Requested for Review: {format_inr(record.total_disputed_amount)} "
                f"(out of Total Billed Amount: {format_inr(record.total_bill_amount)})",
                supports_unicode,
            ),
            fontname=font_bold,
            fontsize=8.8,
            color=(0.04, 0.12, 0.23),
        )
        y += 32

    # 5. Page Numbers & Subtle Footer on Every Page
    total_pages = len(doc)
    for page_idx in range(total_pages):
        p = doc[page_idx]
        footer_y = _PAGE_HEIGHT - 28.0
        p.draw_line(
            pymupdf.Point(_MARGIN_X, footer_y - 10),
            pymupdf.Point(_PAGE_WIDTH - _MARGIN_X, footer_y - 10),
            color=(0.85, 0.89, 0.93),
            width=0.5,
        )
        p.insert_text(
            (_MARGIN_X, footer_y),
            _safe_text(f"{record.dispute_id} | {record.status} | Generated via Structured Template", supports_unicode),
            fontname=font_reg,
            fontsize=8.0,
            color=(0.45, 0.52, 0.6),
        )
        page_label = f"Page {page_idx + 1} of {total_pages}"
        p.insert_text(
            (_PAGE_WIDTH - _MARGIN_X - 58, footer_y),
            page_label,
            fontname=font_reg,
            fontsize=8.0,
            color=(0.45, 0.52, 0.6),
        )

    if supports_unicode:
        doc.subset_fonts()
    pdf_bytes = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return pdf_bytes
