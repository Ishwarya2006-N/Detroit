"""PDF and CSV export builders for MediAudit AI Audit Reports (Task 7)."""

import csv
import io
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import pymupdf

from app.schemas.history_reports import AuditHistoryRecordSchema, AuditHistorySummarySchema
from app.services.audit_service import format_inr

_PAGE_WIDTH = 595.0
_PAGE_HEIGHT = 842.0
_MARGIN_X = 42.0
_MARGIN_TOP = 46.0
_MARGIN_BOTTOM = 50.0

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


def _find_font_file(candidates: tuple[str, ...]) -> str | None:
    for path in candidates:
        if Path(path).is_file():
            return path
    return None


def _safe_text(text: str, supports_unicode: bool) -> str:
    if supports_unicode:
        return text
    return text.replace("₹", "Rs. ").replace("—", "-").replace("–", "-")


def render_audit_report_csv(records: list[AuditHistoryRecordSchema]) -> bytes:
    """Render audit history records as a clean UTF-8 CSV with numeric INR values."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Audit ID",
            "Audit Timestamp (UTC)",
            "Hospital Name",
            "Bill Number",
            "Bill Date",
            "Total Bill Amount (INR)",
            "Audited Line Items",
            "Flagged Findings",
            "Confirmed Findings",
            "Needs Review Findings",
            "Dismissed Findings",
            "Potential Disputed Amount (INR)",
            "Confirmed Disputed Amount (INR)",
            "Audit Status",
            "Dispute Status",
        ]
    )

    for rec in records:
        writer.writerow(
            [
                rec.audit_id,
                rec.audit_timestamp.isoformat(),
                rec.hospital_name or "",
                rec.bill_number or "",
                rec.bill_date or "",
                f"{rec.total_bill_amount:.2f}",
                rec.audited_line_items_count,
                rec.flagged_findings_count,
                rec.confirmed_findings_count,
                rec.needs_review_findings_count,
                rec.dismissed_findings_count,
                f"{rec.potential_disputed_amount:.2f}",
                f"{rec.confirmed_disputed_amount:.2f}",
                rec.audit_status,
                rec.dispute_status,
            ]
        )

    return buf.getvalue().encode("utf-8")


def render_audit_report_pdf(
    summary: AuditHistorySummarySchema,
    records: list[AuditHistoryRecordSchema],
    start_date: str | None = None,
    end_date: str | None = None,
) -> bytes:
    """Render an A4 PDF Audit Summary Report with KPIs, INR formatting, itemized records, and page numbers."""
    regular_font_path = _find_font_file(_REGULAR_FONT_CANDIDATES)
    bold_font_path = _find_font_file(_BOLD_FONT_CANDIDATES) or regular_font_path
    supports_unicode = regular_font_path is not None

    font_reg = "regfont" if supports_unicode else "helv"
    font_bold = "boldfont" if supports_unicode else "hebo"

    doc = pymupdf.open()

    def new_page() -> pymupdf.Page:
        p = doc.new_page(width=_PAGE_WIDTH, height=_PAGE_HEIGHT)
        if supports_unicode and regular_font_path:
            p.insert_font(fontname=font_reg, fontfile=regular_font_path)
            p.insert_font(fontname=font_bold, fontfile=bold_font_path or regular_font_path)
        return p

    page = new_page()
    y = _MARGIN_TOP
    generated_str = datetime.now(timezone.utc).strftime("%d %B %Y, %H:%M UTC")

    def ensure_space(needed: float) -> None:
        nonlocal page, y
        if y + needed > _PAGE_HEIGHT - _MARGIN_BOTTOM:
            page = new_page()
            y = _MARGIN_TOP

    def draw_line(
        text: str,
        x: float = _MARGIN_X,
        size: float = 10.0,
        bold: bool = False,
        color: tuple[float, float, float] = (0.04, 0.12, 0.23),
        gap: float = 14.0,
    ) -> None:
        nonlocal y
        ensure_space(gap)
        page.insert_text(
            (x, y),
            _safe_text(text, supports_unicode),
            fontname=font_bold if bold else font_reg,
            fontsize=size,
            color=color,
        )
        y += gap

    # Title Header
    draw_line("MEDI-AUDIT AI — HOSPITAL BILL AUDIT REPORT", size=13.5, bold=True, gap=18)
    filter_note = (
        f"Date Filter: {start_date or 'Start'} to {end_date or 'Present'}"
        if (start_date or end_date)
        else "Scope: All Session Audit Records"
    )
    draw_line(
        f"Generated: {generated_str}   |   Currency: INR (₹)   |   {filter_note}",
        size=8.8,
        color=(0.35, 0.42, 0.52),
        gap=14,
    )
    page.draw_line(
        pymupdf.Point(_MARGIN_X, y - 4),
        pymupdf.Point(_PAGE_WIDTH - _MARGIN_X, y - 4),
        color=(0.8, 0.85, 0.9),
        width=0.8,
    )
    y += 10

    for n_line in textwrap.wrap(summary.storage_notice, width=95):
        draw_line(n_line, size=8.4, color=(0.38, 0.45, 0.55), gap=11.5)
    y += 10

    # Summary KPI Grid (2 rows x 4 boxes)
    draw_line("Executive Summary Metrics", size=11.0, bold=True, gap=16)
    kpi_items = [
        ("Total Bills Audited", str(summary.total_bills_audited)),
        ("Total Billed Amount", format_inr(summary.total_billed_amount)),
        ("Flagged Findings", str(summary.total_flagged_findings)),
        ("Confirmed / Review / Dismissed", f"{summary.confirmed_findings} / {summary.pending_review_findings} / {summary.dismissed_findings}"),
        ("Potential Disputed", format_inr(summary.total_potential_disputed_amount)),
        ("Confirmed Disputed", format_inr(summary.total_confirmed_disputed_amount)),
    ]

    box_w = (_PAGE_WIDTH - 2 * _MARGIN_X - 16) / 3.0
    box_h = 42.0
    for row_idx in range(2):
        ensure_space(box_h + 10)
        for col_idx in range(3):
            item_idx = row_idx * 3 + col_idx
            label, val = kpi_items[item_idx]
            bx = _MARGIN_X + col_idx * (box_w + 8)
            rect = pymupdf.Rect(bx, y, bx + box_w, y + box_h)
            page.draw_rect(rect, color=(0.82, 0.88, 0.94), fill=(0.97, 0.99, 1.0), width=0.6)
            page.insert_text(
                (bx + 8, y + 14),
                _safe_text(label, supports_unicode),
                fontname=font_reg,
                fontsize=7.6,
                color=(0.38, 0.45, 0.55),
            )
            page.insert_text(
                (bx + 8, y + 31),
                _safe_text(val, supports_unicode),
                fontname=font_bold,
                fontsize=10.5,
                color=(0.04, 0.12, 0.23),
            )
        y += box_h + 8

    y += 8

    # Audit Status Distribution
    if summary.audit_status_distribution:
        draw_line("Audit Status Distribution", size=10.5, bold=True, gap=15)
        for status_name, cnt in summary.audit_status_distribution.items():
            draw_line(f"• {status_name}: {cnt} bill(s)", size=9.2, color=(0.15, 0.22, 0.32), gap=13)
        y += 8

    # Itemized Audit Records Table
    draw_line(f"Itemized Audit Records ({len(records)})", size=11.0, bold=True, gap=16)

    if not records:
        draw_line("No audited hospital bills recorded in the current session for the selected filters.", size=9.5, color=(0.4, 0.46, 0.55), gap=16)
    else:
        col_widths = [58.0, 106.0, 62.0, 56.0, 68.0, 34.0, 68.0, 59.0]
        headers = ["Audit ID", "Hospital", "Bill #", "Audit Date", "Bill Amt", "Flags", "Disputed", "Status"]

        def draw_table_header() -> None:
            nonlocal y
            h_rect = pymupdf.Rect(_MARGIN_X, y, _PAGE_WIDTH - _MARGIN_X, y + 21)
            page.draw_rect(h_rect, color=(0.04, 0.12, 0.23), fill=(0.04, 0.12, 0.23))
            cx = _MARGIN_X + 3
            for idx_h, h_txt in enumerate(headers):
                page.insert_text(
                    (cx, y + 14),
                    _safe_text(h_txt, supports_unicode),
                    fontname=font_bold,
                    fontsize=7.6,
                    color=(1, 1, 1),
                )
                cx += col_widths[idx_h]
            y += 21

        draw_table_header()

        for r_idx, rec in enumerate(records):
            hosp_lines = textwrap.wrap(rec.hospital_name or "Not Specified", width=18, break_long_words=True) or ["-"]
            status_lines = textwrap.wrap(rec.audit_status, width=11, break_long_words=True) or ["-"]
            row_lines = max(len(hosp_lines), len(status_lines), 1)
            row_h = max(22.0, row_lines * 9.5 + 8.0)

            if y + row_h > _PAGE_HEIGHT - _MARGIN_BOTTOM - 16:
                page = new_page()
                y = _MARGIN_TOP
                draw_table_header()

            r_rect = pymupdf.Rect(_MARGIN_X, y, _PAGE_WIDTH - _MARGIN_X, y + row_h)
            fill = (0.97, 0.99, 1.0) if r_idx % 2 == 1 else (1.0, 1.0, 1.0)
            page.draw_rect(r_rect, color=(0.82, 0.87, 0.92), fill=fill, width=0.5)

            cx = _MARGIN_X + 3
            page.insert_text((cx, y + 12.5), rec.audit_id, fontname=font_bold, fontsize=7.4, color=(0.04, 0.12, 0.23))
            cx += col_widths[0]

            for l_i, h_line in enumerate(hosp_lines):
                page.insert_text((cx, y + 12.5 + l_i * 9.5), _safe_text(h_line, supports_unicode), fontname=font_reg, fontsize=7.4, color=(0.12, 0.18, 0.28))
            cx += col_widths[1]

            page.insert_text((cx, y + 12.5), _safe_text((rec.bill_number or "-")[:12], supports_unicode), fontname=font_reg, fontsize=7.4, color=(0.2, 0.26, 0.36))
            cx += col_widths[2]

            page.insert_text((cx, y + 12.5), rec.audit_timestamp.date().isoformat(), fontname=font_reg, fontsize=7.4, color=(0.2, 0.26, 0.36))
            cx += col_widths[3]

            page.insert_text((cx, y + 12.5), _safe_text(format_inr(rec.total_bill_amount), supports_unicode), fontname=font_reg, fontsize=7.4, color=(0.04, 0.12, 0.23))
            cx += col_widths[4]

            page.insert_text((cx, y + 12.5), str(rec.flagged_findings_count), fontname=font_reg, fontsize=7.4, color=(0.2, 0.26, 0.36))
            cx += col_widths[5]

            page.insert_text((cx, y + 12.5), _safe_text(format_inr(rec.potential_disputed_amount), supports_unicode), fontname=font_bold, fontsize=7.4, color=(0.05, 0.46, 0.43))
            cx += col_widths[6]

            for l_i, s_line in enumerate(status_lines):
                page.insert_text((cx, y + 12.5 + l_i * 9.5), _safe_text(s_line, supports_unicode), fontname=font_reg, fontsize=7.0, color=(0.25, 0.32, 0.42))

            y += row_h

    # Page Numbers on Every Page
    total_pages = len(doc)
    for idx_p in range(total_pages):
        p = doc[idx_p]
        fy = _PAGE_HEIGHT - 24.0
        p.draw_line(
            pymupdf.Point(_MARGIN_X, fy - 9),
            pymupdf.Point(_PAGE_WIDTH - _MARGIN_X, fy - 9),
            color=(0.85, 0.89, 0.93),
            width=0.5,
        )
        p.insert_text(
            (_MARGIN_X, fy),
            "MediAudit AI | Audit Summary Report (Session In-Memory Data)",
            fontname=font_reg,
            fontsize=7.8,
            color=(0.45, 0.52, 0.6),
        )
        p.insert_text(
            (_PAGE_WIDTH - _MARGIN_X - 54, fy),
            f"Page {idx_p + 1} of {total_pages}",
            fontname=font_reg,
            fontsize=7.8,
            color=(0.45, 0.52, 0.6),
        )

    if supports_unicode:
        doc.subset_fonts()
    pdf_bytes = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return pdf_bytes
