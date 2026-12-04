"""Tests for hospital bill upload validation, PyMuPDF extraction, and OCR fallback."""

import io
import unittest

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.utils.bill_parser import parse_bill_text


def _build_digital_pdf(lines: list[str]) -> bytes:
    """Create a synthetic in-memory digital PDF for test verification."""
    doc = pymupdf.open()
    page = doc.new_page()
    y = 72
    for line in lines:
        page.insert_text((50, y), line, fontsize=11)
        y += 18
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _build_positioned_table_pdf() -> bytes:
    """Create a PDF with separate x/y cell coordinates mimicking real hospital bill PDFs."""
    doc = pymupdf.open()
    page = doc.new_page()

    # Two-column header
    page.insert_text((50, 60), "Sunrise Multispecialty Hospital", fontsize=14)
    page.insert_text((360, 60), "Bill No: SMH-2026-4419", fontsize=11)
    page.insert_text((360, 78), "Bill Date: 2026-11-22", fontsize=11)

    # Table headers placed at separate column X positions
    headers = [("Item / Medicine", 50), ("Qty", 290), ("Unit Price", 360), ("Total", 460)]
    for label, x in headers:
        page.insert_text((x, 120), label, fontsize=11)

    rows = [
        ("1. General Medicine Consultation", "1", "$150.00", "$150.00"),
        ("2. Cefotaxime 1g Injection", "4 vials", "$45.00", "$180.00"),
        ("3. Paracetamol 500mg Tablets", "10 tabs", "$2.50", "$25.00"),
        ("4. Complete Blood Count (CBC)", "1", "$85.00", "$85.00"),
        ("5. MRI Brain Scan", "1", "$1,250.00", "$1,250.00"),
    ]
    y = 148
    for desc, qty, unit, total in rows:
        page.insert_text((50, y), desc, fontsize=10)
        page.insert_text((290, y), qty, fontsize=10)
        page.insert_text((360, y), unit, fontsize=10)
        page.insert_text((460, y), total, fontsize=10)
        y += 22

    # Summary rows with wide column gap between label and value
    page.insert_text((340, y + 14), "Subtotal", fontsize=10)
    page.insert_text((460, y + 14), "$1,690.00", fontsize=10)
    page.insert_text((340, y + 36), "Grand Total", fontsize=11)
    page.insert_text((460, y + 36), "$1,690.00", fontsize=11)

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _build_png_bytes() -> bytes:
    """Create a valid in-memory PNG image."""
    buf = io.BytesIO()
    img = Image.new("RGB", (320, 120), color=(255, 255, 255))
    img.save(buf, format="PNG")
    return buf.getvalue()


class BillUploadApiTests(unittest.TestCase):
    """Test suite for /api/bills endpoints and parser variations."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_health_endpoint_preserved(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "ok")

    def test_ocr_status_endpoint(self) -> None:
        res = self.client.get("/api/bills/ocr-status")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["ocr_engine"], "tesseract")
        self.assertIn("ocr_available", body)

    def test_positioned_5_item_hospital_pdf_extraction(self) -> None:
        pdf_bytes = _build_positioned_table_pdf()
        res = self.client.post(
            "/api/bills/upload",
            files={"file": ("hospital_statement.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["extraction_status"], "extracted")
        self.assertEqual(data["extraction_method"], "pymupdf")
        self.assertEqual(data["header"]["hospital_name"], "Sunrise Multispecialty Hospital")
        self.assertEqual(data["header"]["bill_number"], "SMH-2026-4419")
        self.assertEqual(data["header"]["bill_date"], "2026-11-22")
        self.assertEqual(data["header"]["total_amount"], 1690.0)
        self.assertEqual(data["unreadable_fields"], [])
        self.assertEqual(len(data["line_items"]), 5)

        self.assertEqual(data["line_items"][0]["service_name"], "General Medicine Consultation")
        self.assertEqual(data["line_items"][0]["quantity"], 1.0)
        self.assertEqual(data["line_items"][0]["unit_price"], 150.0)
        self.assertEqual(data["line_items"][0]["total_amount"], 150.0)

        self.assertEqual(data["line_items"][1]["service_name"], "Cefotaxime 1g Injection")
        self.assertEqual(data["line_items"][1]["quantity"], 4.0)
        self.assertEqual(data["line_items"][1]["unit_price"], 45.0)
        self.assertEqual(data["line_items"][1]["total_amount"], 180.0)

        self.assertEqual(data["line_items"][4]["service_name"], "MRI Brain Scan")
        self.assertEqual(data["line_items"][4]["unit_price"], 1250.0)
        self.assertEqual(data["line_items"][4]["total_amount"], 1250.0)

    def test_digital_pdf_full_extraction(self) -> None:
        pdf_bytes = _build_digital_pdf(
            [
                "Hospital Name: Mercy General Medical Center",
                "Bill Number: INV-2026-8841",
                "Bill Date: 2026-11-20",
                "Description    Qty    Unit Price    Total",
                "CBC Blood Panel    2    120.00    240.00",
                "IV Saline 500ml    3    45.50    136.50",
                "Total Amount: 376.50",
            ]
        )
        res = self.client.post(
            "/api/bills/upload",
            files={"file": ("sample_bill.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["extraction_status"], "extracted")
        self.assertEqual(data["header"]["hospital_name"], "Mercy General Medical Center")
        self.assertEqual(data["header"]["bill_number"], "INV-2026-8841")
        self.assertEqual(data["header"]["bill_date"], "2026-11-20")
        self.assertEqual(data["header"]["total_amount"], 376.5)
        self.assertEqual(len(data["line_items"]), 2)

    def test_parser_stacked_cells_and_split_total_layout(self) -> None:
        stacked_text = """
        Metro Healthcare Hospital
        Invoice #: MH-902
        Invoice Date: 15 Nov 2026
        Description
        Quantity
        Unit Price
        Amount
        Total Knee Replacement Consultation
        1
        300.00
        300.00
        Amoxicillin 500mg
        10
        5.50
        55.00
        Grand Total
        $355.00
        """
        parsed = parse_bill_text(stacked_text)
        self.assertEqual(parsed.hospital_name, "Metro Healthcare Hospital")
        self.assertEqual(parsed.bill_number, "MH-902")
        self.assertEqual(parsed.bill_date, "15 Nov 2026")
        self.assertEqual(parsed.total_amount, 355.0)
        self.assertEqual(len(parsed.line_items), 2)
        self.assertEqual(parsed.line_items[0].service_name, "Total Knee Replacement Consultation")
        self.assertEqual(parsed.line_items[1].quantity, 10.0)
        self.assertEqual(parsed.line_items[1].total_amount, 55.0)

    def test_parser_pipe_and_multiplier_formats(self) -> None:
        text = """
        Facility: Valley Diagnostics Clinic
        Bill No: VDC-11
        Date of Service: 2026-11-10
        Service | Qty | Rate | Total
        Ultrasound Abdomen | 1 | Rs. 1,200.00 | Rs. 1,200.00
        Vitamin D3 Capsule 2 x ₹40.00 = ₹80.00
        Net Payable (INR): 1,280.00 INR
        """
        parsed = parse_bill_text(text)
        self.assertEqual(parsed.hospital_name, "Valley Diagnostics Clinic")
        self.assertEqual(parsed.bill_number, "VDC-11")
        self.assertEqual(parsed.total_amount, 1280.0)
        self.assertEqual(len(parsed.line_items), 2)
        self.assertEqual(parsed.line_items[0].unit_price, 1200.0)
        self.assertEqual(parsed.line_items[1].quantity, 2.0)
        self.assertEqual(parsed.line_items[1].total_amount, 80.0)

    def test_digital_pdf_partial_does_not_invent_missing_fields(self) -> None:
        pdf_bytes = _build_digital_pdf(
            [
                "City Care Clinic",
                "Chest X-Ray    150.00",
            ]
        )
        res = self.client.post(
            "/api/bills/upload",
            files={"file": ("partial_bill.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["extraction_status"], "partial")
        self.assertEqual(data["header"]["hospital_name"], "City Care Clinic")
        self.assertIsNone(data["header"]["bill_number"])
        self.assertIsNone(data["header"]["bill_date"])
        self.assertIsNone(data["header"]["total_amount"])
        self.assertIn("bill_number", data["unreadable_fields"])
        self.assertIn("bill_date", data["unreadable_fields"])
        self.assertEqual(len(data["line_items"]), 1)
        self.assertIsNone(data["line_items"][0]["quantity"])
        self.assertIsNone(data["line_items"][0]["unit_price"])
        self.assertEqual(data["line_items"][0]["total_amount"], 150.0)

    def test_image_upload_handles_ocr_gracefully(self) -> None:
        png_bytes = _build_png_bytes()
        res = self.client.post(
            "/api/bills/upload",
            files={"file": ("scan.png", png_bytes, "image/png")},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn(data["extraction_status"], {"ocr_unavailable", "failed"})
        self.assertNotEqual(data["extraction_status"], "extracted")

    def test_rejects_unsupported_extension(self) -> None:
        res = self.client.post(
            "/api/bills/upload",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        self.assertEqual(res.status_code, 400)

    def test_rejects_invalid_pdf_magic_bytes(self) -> None:
        res = self.client.post(
            "/api/bills/upload",
            files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
        )
        self.assertEqual(res.status_code, 400)

    def test_rejects_file_over_20mb(self) -> None:
        oversized = b"%PDF-" + (b"0" * (20 * 1024 * 1024 + 10))
        res = self.client.post(
            "/api/bills/upload",
            files={"file": ("huge.pdf", oversized, "application/pdf")},
        )
        self.assertEqual(res.status_code, 413)


if __name__ == "__main__":
    unittest.main()
