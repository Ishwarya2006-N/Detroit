"""Comprehensive tests for Innovation 1: Clinical Evidence Intelligence Graph."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, delete, inspect, select, text

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

from app.database import get_session_factory, init_db
from app.main import app
from app.models.audit import AuditedBill
from app.models.evidence import (
    AuditedBillLineItem,
    ClinicalEvidenceDocument,
    EvidenceGraphEdge,
    EvidenceGraphNode,
    EvidenceVerificationResult,
)
from app.services.history_service import clear_audit_history

_BACKEND_DIR = Path(__file__).resolve().parent.parent


def _build_multipage_pdf(pages_lines: list[list[str]]) -> bytes:
    """Create a synthetic multi-page digital PDF for clinical evidence tests."""
    doc = pymupdf.open()
    for lines in pages_lines:
        page = doc.new_page()
        y = 72
        for line in lines:
            page.insert_text((50, y), line, fontsize=11)
            y += 18
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _build_blank_png() -> bytes:
    img = Image.new("RGB", (240, 80), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class ClinicalEvidenceGraphTests(unittest.TestCase):
    """Test suite for Clinical Evidence Upload, Extraction, Matching, NetworkX Graph, Persistence, and Migration."""

    @classmethod
    def setUpClass(cls) -> None:
        init_db(force_create_all=True)
        cls.client = TestClient(app)

    def _clear_evidence_and_audit_tables(self) -> None:
        session = get_session_factory()()
        try:
            session.execute(delete(EvidenceVerificationResult))
            session.execute(delete(EvidenceGraphEdge))
            session.execute(delete(EvidenceGraphNode))
            session.execute(delete(ClinicalEvidenceDocument))
            session.execute(delete(AuditedBillLineItem))
            session.commit()
        finally:
            session.close()
        clear_audit_history()

    def setUp(self) -> None:
        self._clear_evidence_and_audit_tables()

    def tearDown(self) -> None:
        self._clear_evidence_and_audit_tables()

    def test_document_validation_rejects_invalid_and_empty_uploads(self) -> None:
        # Missing both file and manual_text
        res_missing = self.client.post(
            "/api/evidence/upload",
            data={"document_type": "doctor_prescription"},
        )
        self.assertEqual(res_missing.status_code, 400)

        # Unsupported extension
        res_ext = self.client.post(
            "/api/evidence/upload",
            data={"document_type": "laboratory_report"},
            files={"file": ("notes.txt", b"CBC normal", "text/plain")},
        )
        self.assertEqual(res_ext.status_code, 400)

        # Empty PDF
        res_empty = self.client.post(
            "/api/evidence/upload",
            data={"document_type": "discharge_summary"},
            files={"file": ("empty.pdf", b"", "application/pdf")},
        )
        self.assertEqual(res_empty.status_code, 400)

        # Bad magic bytes for PDF
        res_fake_pdf = self.client.post(
            "/api/evidence/upload",
            data={"document_type": "medical_procedure_record"},
            files={"file": ("fake.pdf", b"NOT_A_PDF", "application/pdf")},
        )
        self.assertEqual(res_fake_pdf.status_code, 400)

    def test_ocr_unavailable_and_manual_text_fallback_never_invent_data(self) -> None:
        with patch("app.services.extraction_service._resolve_tesseract_cmd", return_value=None):
            res_img = self.client.post(
                "/api/evidence/upload",
                data={"document_type": "laboratory_report", "bill_id": "BILL-OCR-01"},
                files={"file": ("scanned_lab.png", _build_blank_png(), "image/png")},
            )
        self.assertEqual(res_img.status_code, 200)
        body_img = res_img.json()
        self.assertEqual(body_img["extraction_status"], "ocr_unavailable")
        self.assertFalse(body_img["ocr_available"])
        self.assertEqual(body_img["tests"], [])
        self.assertEqual(body_img["medicines"], [])
        self.assertEqual(body_img["procedures"], [])

        # Manual text entry fallback works cleanly
        res_manual = self.client.post(
            "/api/evidence/upload",
            data={
                "document_type": "doctor_prescription",
                "bill_id": "BILL-OCR-01",
                "manual_text": "Date: 2026-11-28\nTab Paracetamol 500mg Qty: 10\nDiagnosis: Acute viral fever",
            },
        )
        self.assertEqual(res_manual.status_code, 200)
        body_manual = res_manual.json()
        self.assertEqual(body_manual["extraction_status"], "manual_text")
        self.assertEqual(len(body_manual["medicines"]), 1)
        self.assertEqual(body_manual["medicines"][0]["quantity"], 10.0)
        self.assertIn("2026-11-28", body_manual["dates"])

    def test_clinical_extraction_preserves_page_numbers_and_scrubs_pii(self) -> None:
        pdf_bytes = _build_multipage_pdf(
            [
                [
                    "SYNTHETIC CLINICAL DISCHARGE SUMMARY",
                    "Patient Name: Synthetic DoNotStore",
                    "Phone: 9876543210",
                    "MRN: MRN-SECRET-999",
                    "Aadhaar: 1234-5678-9012",
                    "Date: 2026-11-20",
                    "Diagnosis: Uncomplicated Acute Gastritis",
                    "Tab Pantoprazole 40mg Qty: 5",
                ],
                [
                    "INVESTIGATIONS & PROCEDURES",
                    "Date: 2026-11-21",
                    "Complete Blood Count (CBC) Qty: 1",
                    "MRI Brain Scan - Cancelled / Not Performed",
                ],
            ]
        )

        res = self.client.post(
            "/api/evidence/upload",
            data={"document_type": "discharge_summary", "bill_id": "BILL-PII-01"},
            files={"file": ("synthetic_summary.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["page_count"], 2)
        self.assertEqual(len(data["medicines"]), 1)
        self.assertEqual(data["medicines"][0]["page_number"], 1)
        self.assertEqual(data["medicines"][0]["quantity"], 5.0)
        self.assertEqual(len(data["tests"]), 2)
        self.assertEqual(data["tests"][0]["page_number"], 2)
        self.assertIn("cancelled", data["tests"][1]["conflict_markers"])

        serialized = str(data)
        self.assertNotIn("Synthetic DoNotStore", serialized)
        self.assertNotIn("9876543210", serialized)
        self.assertNotIn("MRN-SECRET-999", serialized)
        self.assertNotIn("1234-5678-9012", serialized)

    def test_evidence_matching_networkx_graph_reviewer_actions_and_historical_persistence(self) -> None:
        # 1. Run standard Task 4 audit first (persists AuditedBill, AuditFinding, and AuditedBillLineItem rows)
        audit_payload = {
            "header": {
                "hospital_name": "Synthetic Care Institute",
                "bill_number": "SCI-2026-500",
                "bill_date": "2026-11-28",
                "total_amount": 13500.0,
            },
            "line_items": [
                {
                    "item_id": "item-1",
                    "service_name": "Complete Blood Count (CBC)",
                    "quantity": 1,
                    "unit_price": 450.0,
                    "total_amount": 450.0,
                },
                {
                    "item_id": "item-2",
                    "service_name": "Tab Paracetamol 500mg",
                    "quantity": 10,
                    "unit_price": 15.0,
                    "total_amount": 150.0,
                },
                {
                    "item_id": "item-3",
                    "service_name": "MRI Brain Scan",
                    "quantity": 1,
                    "unit_price": 12000.0,
                    "total_amount": 12000.0,
                },
                {
                    "item_id": "item-4",
                    "service_name": "Surgical Consumables Pack",
                    "quantity": 1,
                    "unit_price": 900.0,
                    "total_amount": 900.0,
                },
            ],
        }
        audit_res = self.client.post("/api/audit/run", json=audit_payload)
        self.assertEqual(audit_res.status_code, 200)
        audit_id = audit_res.json()["audit_id"]

        # Verify all 4 reviewed line items were persisted in audited_bill_line_items
        session = get_session_factory()()
        try:
            bill_row = session.scalar(select(AuditedBill).where(AuditedBill.audit_id == audit_id))
            self.assertIsNotNone(bill_row)
            assert bill_row is not None
            saved_line_items = session.scalars(
                select(AuditedBillLineItem).where(AuditedBillLineItem.audited_bill_id == bill_row.id)
            ).all()
            self.assertEqual(len(saved_line_items), 4)
        finally:
            session.close()

        # 2. Upload Prescription (qty conflict on Paracetamol: Rx qty 4 vs billed qty 10) & Lab Report (CBC matched, MRI cancelled)
        rx_pdf = _build_multipage_pdf(
            [
                [
                    "DOCTOR PRESCRIPTION",
                    "Date: 2026-11-28",
                    "Diagnosis: Fever & Headache Workup",
                    "Tab Paracetamol 500mg Qty: 4",
                ]
            ]
        )
        lab_pdf = _build_multipage_pdf(
            [
                [
                    "LABORATORY REPORT",
                    "Date: 2026-11-28",
                    "Complete Blood Count (CBC) Qty: 1",
                    "MRI Brain Scan - Cancelled / Not Performed",
                ]
            ]
        )

        up_rx = self.client.post(
            "/api/evidence/upload",
            data={"document_type": "doctor_prescription", "bill_id": audit_id},
            files={"file": ("rx_order.pdf", rx_pdf, "application/pdf")},
        )
        self.assertEqual(up_rx.status_code, 200)

        up_lab = self.client.post(
            "/api/evidence/upload",
            data={"document_type": "laboratory_report", "bill_id": audit_id},
            files={"file": ("lab_report.pdf", lab_pdf, "application/pdf")},
        )
        self.assertEqual(up_lab.status_code, 200)

        # 3. Call POST /api/evidence/analyze with ONLY bill_id (proving historical DB line-item + finding reconstruction!)
        analyze_res = self.client.post(
            "/api/evidence/analyze",
            json={"bill_id": audit_id},
        )
        self.assertEqual(analyze_res.status_code, 200)
        analyzed = analyze_res.json()

        by_item = {r["item_id"]: r for r in analyzed["results"]}
        self.assertEqual(by_item["item-1"]["classification"], "Evidence Matched")
        self.assertEqual(by_item["item-2"]["classification"], "Conflicting Information")
        self.assertEqual(by_item["item-3"]["classification"], "Conflicting Information")
        self.assertEqual(by_item["item-4"]["classification"], "Supporting Evidence Missing")
        self.assertIn(
            "never proves a service was not performed",
            by_item["item-4"]["explanation"].lower(),
        )

        # Linked Task 4 AuditFinding connected to item-3 (MRI Brain Scan unusual price)
        self.assertGreater(len(by_item["item-3"]["linked_finding_ids"]), 0)

        # Verify NetworkX graph payload via both analyze response and GET /api/evidence/graph/{bill_id}
        graph_res = self.client.get(f"/api/evidence/graph/{audit_id}")
        self.assertEqual(graph_res.status_code, 200)
        graph = graph_res.json()
        self.assertEqual(graph["graph_engine"], "networkx")
        self.assertGreater(graph["metrics"]["total_nodes"], 5)
        self.assertGreater(graph["metrics"]["total_edges"], 4)
        node_types = {n["node_type"] for n in graph["nodes"]}
        self.assertTrue({"document", "clinical_evidence", "medicine", "test", "bill_item", "audit_finding"}.issubset(node_types))
        rel_types = {e["relationship_type"] for e in graph["edges"]}
        self.assertTrue({"documents_entity", "supports", "contradicts", "flagged_in_audit"}.issubset(rel_types))

        # 4. Submit human reviewer actions (confirm, dismiss, request additional evidence)
        review_res = self.client.post(
            f"/api/evidence/results/{audit_id}/review",
            json={
                "updates": [
                    {
                        "result_id": by_item["item-1"]["result_id"],
                        "reviewer_decision": "confirmed",
                        "reviewer_note": "CBC verified against lab sheet.",
                    },
                    {
                        "result_id": by_item["item-4"]["result_id"],
                        "reviewer_decision": "additional_evidence_requested",
                        "reviewer_note": "Request OT nursing consumable sheet.",
                    },
                    {
                        "result_id": by_item["item-2"]["result_id"],
                        "reviewer_decision": "dismissed",
                        "reviewer_note": "Pharmacy dispense split across shift.",
                    },
                ]
            },
        )
        self.assertEqual(review_res.status_code, 200)
        reviewed = review_res.json()
        self.assertEqual(reviewed["summary"]["reviewer_confirmed_count"], 1)
        self.assertEqual(reviewed["summary"]["reviewer_additional_requested_count"], 1)
        self.assertEqual(reviewed["summary"]["reviewer_dismissed_count"], 1)

        # 5. Verify GET /api/evidence/results/{bill_id} & direct DB query
        fetched_res = self.client.get(f"/api/evidence/results/{audit_id}")
        self.assertEqual(fetched_res.status_code, 200)
        fetched = fetched_res.json()
        self.assertEqual(fetched["summary"]["evidence_matched_count"], 1)
        self.assertEqual(fetched["summary"]["conflicting_information_count"], 2)
        self.assertEqual(fetched["summary"]["supporting_evidence_missing_count"], 1)

        session = get_session_factory()()
        try:
            node_count = len(
                session.scalars(select(EvidenceGraphNode).where(EvidenceGraphNode.bill_reference == audit_id)).all()
            )
            edge_count = len(
                session.scalars(select(EvidenceGraphEdge).where(EvidenceGraphEdge.bill_reference == audit_id)).all()
            )
            self.assertEqual(node_count, graph["metrics"]["total_nodes"])
            self.assertEqual(edge_count, graph["metrics"]["total_edges"])
        finally:
            session.close()

    def test_source_document_preview_endpoint_returns_safe_pages_and_no_fabrication(self) -> None:
        # 1. Multi-page PDF preview focuses page 2 and scrubs patient PII
        pdf_bytes = _build_multipage_pdf(
            [
                [
                    "DOCTOR PRESCRIPTION PAGE 1",
                    "Patient Name: Sensitive Patient Name",
                    "Phone: 9876543210",
                    "Date: 2026-12-01",
                    "Tab Paracetamol 500mg Qty: 6",
                ],
                [
                    "FOLLOW-UP ORDERS PAGE 2",
                    "Complete Blood Count (CBC) Qty: 1",
                ],
            ]
        )
        up_pdf = self.client.post(
            "/api/evidence/upload",
            data={"document_type": "doctor_prescription", "bill_id": "BILL-PREV-1"},
            files={"file": ("rx_multipage.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(up_pdf.status_code, 200)
        doc_id = up_pdf.json()["document_id"]

        prev_p2 = self.client.get(f"/api/evidence/documents/{doc_id}?page=2")
        self.assertEqual(prev_p2.status_code, 200)
        body = prev_p2.json()
        self.assertEqual(body["document_id"], doc_id)
        self.assertEqual(body["requested_page"], 2)
        self.assertEqual(body["page_count"], 2)
        self.assertEqual(len(body["pages"]), 2)
        self.assertIn("Tab Paracetamol 500mg Qty: 6", body["pages"][0]["safe_text"])
        self.assertIn("Complete Blood Count (CBC) Qty: 1", body["pages"][1]["safe_text"])
        self.assertNotIn("Sensitive Patient Name", str(body))
        self.assertNotIn("9876543210", str(body))

        # 2. OCR unavailable upload reports has_readable_text=False without inventing text
        with patch("app.services.extraction_service._resolve_tesseract_cmd", return_value=None):
            up_ocr = self.client.post(
                "/api/evidence/upload",
                data={"document_type": "laboratory_report", "bill_id": "BILL-PREV-1"},
                files={"file": ("scan.png", _build_blank_png(), "image/png")},
            )
        self.assertEqual(up_ocr.status_code, 200)
        ocr_doc_id = up_ocr.json()["document_id"]
        prev_ocr = self.client.get(f"/api/evidence/documents/{ocr_doc_id}")
        self.assertEqual(prev_ocr.status_code, 200)
        self.assertEqual(prev_ocr.json()["pages"][0]["safe_text"], "")
        self.assertFalse(prev_ocr.json()["pages"][0]["has_readable_text"])

        # 3. Unknown document returns 404
        res_404 = self.client.get("/api/evidence/documents/DOC-DOESNOTEXIST")
        self.assertEqual(res_404.status_code, 404)

    def test_quantity_mismatch_detection_for_prescription_vs_bill_case(self) -> None:
        # Exact reported scenario: Rx Paracetamol 500mg, quantity 5 tablets vs Bill Paracetamol 500mg, quantity 10 tablets
        # Also test multi-line quantity + lab test + procedure quantity comparison + discharge summary non-double-count
        bill_id = "BILL-QTY-5VS10"
        up_rx = self.client.post(
            "/api/evidence/upload",
            data={
                "document_type": "doctor_prescription",
                "bill_id": bill_id,
                "manual_text": (
                    "Paracetamol 500mg, quantity 5 tablets\n"
                    "Amoxicillin 500mg\n"
                    "Quantity: 10 capsules"
                ),
            },
        )
        self.assertEqual(up_rx.status_code, 200)
        rx_body = up_rx.json()
        self.assertEqual(rx_body["medicines"][0]["quantity"], 5.0)
        self.assertEqual(rx_body["medicines"][0]["unit"], "tablet")
        self.assertEqual(rx_body["medicines"][1]["quantity"], 10.0)
        self.assertEqual(rx_body["medicines"][1]["unit"], "capsule")

        # Discharge summary reiterating the same Rx (must NOT double-count 5+5=10 against bill qty 10)
        up_ds = self.client.post(
            "/api/evidence/upload",
            data={
                "document_type": "discharge_summary",
                "bill_id": bill_id,
                "manual_text": "Paracetamol 500mg Qty: 5 tablets",
            },
        )
        self.assertEqual(up_ds.status_code, 200)

        # Lab & Procedure records for test & procedure quantity comparisons
        up_lab = self.client.post(
            "/api/evidence/upload",
            data={
                "document_type": "laboratory_report",
                "bill_id": bill_id,
                "manual_text": "Complete Blood Count (CBC) - Qty: 1 test",
            },
        )
        self.assertEqual(up_lab.status_code, 200)

        up_proc = self.client.post(
            "/api/evidence/upload",
            data={
                "document_type": "medical_procedure_record",
                "bill_id": bill_id,
                "manual_text": "Physiotherapy - 1 sitting",
            },
        )
        self.assertEqual(up_proc.status_code, 200)

        analyze_res = self.client.post(
            "/api/evidence/analyze",
            json={
                "bill_id": bill_id,
                "line_items": [
                    {
                        "item_id": "p1",
                        "service_name": "Paracetamol 500mg, quantity 10 tablets",
                        "quantity": 10,
                        "unit_price": 10.0,
                        "total_amount": 100.0,
                    },
                    {
                        "item_id": "p2",
                        "service_name": "Amoxicillin 500mg Capsules",
                        "quantity": 6,
                        "unit_price": 20.0,
                        "total_amount": 120.0,
                    },
                    {
                        "item_id": "t1",
                        "service_name": "Complete Blood Count (CBC)",
                        "quantity": 2,
                        "unit_price": 450.0,
                        "total_amount": 900.0,
                    },
                    {
                        "item_id": "pr1",
                        "service_name": "Physiotherapy Session",
                        "quantity": 1,
                        "unit_price": 700.0,
                        "total_amount": 700.0,
                    },
                ],
            },
        )
        self.assertEqual(analyze_res.status_code, 200)
        data = analyze_res.json()
        self.assertEqual(data["summary"]["conflicting_information_count"], 3)
        self.assertEqual(data["summary"]["evidence_matched_count"], 1)

        by_item = {r["item_id"]: r for r in data["results"]}

        # Paracetamol 10 billed vs 5 prescribed -> Conflicting Information with both values & sources, non-fraudulent wording
        p1 = by_item["p1"]
        self.assertEqual(p1["classification"], "Conflicting Information")
        self.assertIn("10 tablet(s)", p1["explanation"])
        self.assertIn("5 tablet(s)", p1["explanation"])
        self.assertIn("manual_doctor_prescription.txt", p1["explanation"])
        self.assertNotIn("proven fraud", p1["explanation"].lower())
        self.assertIn("does not constitute fraud", p1["explanation"].lower())

        # Amoxicillin 6 billed vs 10 prescribed (lesser billed quantity also detected as mismatch)
        self.assertEqual(by_item["p2"]["classification"], "Conflicting Information")
        self.assertIn("6 capsule(s)", by_item["p2"]["explanation"])
        self.assertIn("10 capsule(s)", by_item["p2"]["explanation"])

        # Lab test 2 billed vs 1 documented -> Conflicting Information
        self.assertEqual(by_item["t1"]["classification"], "Conflicting Information")

        # Physiotherapy 1 session billed vs 1 sitting documented -> normalized sitting==session -> Evidence Matched
        self.assertEqual(by_item["pr1"]["classification"], "Evidence Matched")

        # Verify graph contradicts edges carry quantity_mismatch metadata
        contradicts_edges = [
            e for e in data["graph"]["edges"]
            if e["relationship_type"] == "contradicts" and e["target_node_id"] == "bill:p1"
        ]
        self.assertGreaterEqual(len(contradicts_edges), 1)
        self.assertEqual(contradicts_edges[0]["metadata"]["conflict_type"], "quantity_mismatch")

    def test_quantity_matching_missing_quantities_incompatible_units_and_missing_docs(self) -> None:
        bill_id = "BILL-UNITS-EDGE"
        up_rx = self.client.post(
            "/api/evidence/upload",
            data={
                "document_type": "doctor_prescription",
                "bill_id": bill_id,
                "manual_text": (
                    "Tab Paracetamol 500mg Qty: 5 tabs\n"
                    "Normal Saline IV Qty: 1 L\n"
                    "Azithromycin 500mg Qty: 2 strips\n"
                    "Pantoprazole 40mg"
                ),
            },
        )
        self.assertEqual(up_rx.status_code, 200)

        # Also test direct Hospital Bill document upload comparison without prior audit items
        up_hb = self.client.post(
            "/api/evidence/upload",
            data={
                "document_type": "hospital_bill",
                "bill_id": bill_id,
                "manual_text": (
                    "Paracetamol 500mg Tablets Qty: 5\n"
                    "Normal Saline IV Qty: 1000 ml\n"
                    "Azithromycin 500mg Tablets Qty: 10\n"
                    "Pantoprazole 40mg Qty: 4\n"
                    "ECG Monitoring Qty: 1"
                ),
            },
        )
        self.assertEqual(up_hb.status_code, 200)

        analyze_res = self.client.post("/api/evidence/analyze", json={"bill_id": bill_id})
        self.assertEqual(analyze_res.status_code, 200)
        data = analyze_res.json()

        by_name = {r["service_name"]: r for r in data["results"]}

        # 5 tabs == 5 tablets -> Evidence Matched
        self.assertEqual(by_name["Paracetamol 500mg Tablets"]["classification"], "Evidence Matched")
        # 1000 ml == 1 L -> exact metric conversion -> Evidence Matched
        self.assertEqual(by_name["Normal Saline IV"]["classification"], "Evidence Matched")
        # 10 tablets vs 2 strips -> incompatible units -> NOT conflict, routed to Needs Human Review
        self.assertEqual(by_name["Azithromycin 500mg Tablets"]["classification"], "Needs Human Review")
        self.assertIn("cannot be automatically equated", by_name["Azithromycin 500mg Tablets"]["explanation"].lower())
        # Missing clinical quantity (Pantoprazole has no Rx quantity) -> Evidence Matched (never fabricated)
        self.assertEqual(by_name["Pantoprazole 40mg"]["classification"], "Evidence Matched")
        # Missing documentation (ECG Monitoring not in Rx) -> Supporting Evidence Missing (never conflict)
        self.assertEqual(by_name["ECG Monitoring"]["classification"], "Supporting Evidence Missing")
        self.assertEqual(data["summary"]["conflicting_information_count"], 0)

    def test_alembic_0002_migration_is_strictly_additive_and_preserves_existing_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_db = Path(tmp_dir) / "migration_0002_safety.db"
            sqlite_url = f"sqlite+pysqlite:///{tmp_db.as_posix()}"

            alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
            alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
            alembic_cfg.set_main_option("sqlalchemy.url", sqlite_url)

            # Start at 0001 and insert a synthetic pre-existing AuditedBill row
            command.upgrade(alembic_cfg, "0001_initial_schema")
            eng1 = create_engine(sqlite_url)
            try:
                with eng1.begin() as conn:
                    conn.execute(
                        text(
                            "INSERT INTO audited_bills "
                            "(audit_id, hospital_name, bill_number, bill_date, currency, total_bill_amount, "
                            "audited_line_items_count, flagged_findings_count, confirmed_findings_count, "
                            "needs_review_findings_count, dismissed_findings_count, potential_disputed_amount, "
                            "confirmed_disputed_amount, audit_status, category_counts, severity_counts, created_at, updated_at) "
                            "VALUES ('AUD-EXISTING1', 'Legacy General Hospital', 'LGH-100', '2026-11-01', 'INR', 5000.0, "
                            "2, 0, 0, 0, 0, 0.0, 0.0, 'Completed', '{}', '{}', '2026-11-01 10:00:00', '2026-11-01 10:00:00')"
                        )
                    )
            finally:
                eng1.dispose()

            # Upgrade to 0002 (head)
            command.upgrade(alembic_cfg, "head")
            eng2 = create_engine(sqlite_url)
            try:
                tables = set(inspect(eng2).get_table_names())
                self.assertTrue(
                    {
                        "audited_bills",
                        "audit_findings",
                        "reviewer_decisions",
                        "insurance_evaluations",
                        "dispute_letters",
                        "audited_bill_line_items",
                        "clinical_evidence_documents",
                        "evidence_graph_nodes",
                        "evidence_graph_edges",
                        "evidence_verification_results",
                    }.issubset(tables)
                )
                with eng2.connect() as conn:
                    existing = conn.execute(
                        text("SELECT audit_id, hospital_name FROM audited_bills WHERE audit_id = 'AUD-EXISTING1'")
                    ).fetchone()
                    self.assertIsNotNone(existing)
                    assert existing is not None
                    self.assertEqual(existing[1], "Legacy General Hospital")
            finally:
                eng2.dispose()

            # Downgrade back to 0001 cleanly and verify legacy record remains intact
            command.downgrade(alembic_cfg, "0001_initial_schema")
            eng3 = create_engine(sqlite_url)
            try:
                tables_after = set(inspect(eng3).get_table_names())
                self.assertIn("audited_bills", tables_after)
                self.assertNotIn("clinical_evidence_documents", tables_after)
                with eng3.connect() as conn:
                    preserved = conn.execute(
                        text("SELECT audit_id FROM audited_bills WHERE audit_id = 'AUD-EXISTING1'")
                    ).fetchone()
                    self.assertIsNotNone(preserved)
            finally:
                eng3.dispose()

            command.upgrade(alembic_cfg, "head")


if __name__ == "__main__":
    unittest.main()
