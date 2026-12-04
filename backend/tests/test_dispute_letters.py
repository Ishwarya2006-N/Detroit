"""Comprehensive tests for Task 6: Hospital Bill Dispute Letter Generation & PDF Download."""

import unittest

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

import pymupdf
from fastapi.testclient import TestClient

from app.main import app


class DisputeLetterTests(unittest.TestCase):
    """Test suite for /api/disputes endpoints, template safety, and PDF rendering."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _sample_generate_payload(self, **overrides) -> dict:
        payload = {
            "header": {
                "hospital_name": "Apollo Care Hospital",
                "bill_number": "ACH-2026-551",
                "bill_date": "2026-11-24",
                "total_amount": 25850.0,
            },
            "patient": {
                "patient_name": "Aarav Sharma",
                "patient_id": "UHID-88412",
                "contact_info": "aarav@example.com",
                "insurer_name": "Star Health Insurance (Illustrative Sample)",
                "policy_number": "POL-2026-9910",
            },
            "findings": [
                {
                    "finding_id": "f1",
                    "item_id": "item-1",
                    "row_numbers": [1, 2],
                    "service_name": "Paracetamol 500mg Tablets",
                    "issue_category": "duplicate_charge",
                    "severity": "high",
                    "explanation": "Repeated entry with identical unit price (₹5.00).",
                    "original_amount": 50.0,
                    "potential_disputed_amount": 50.0,
                    "rule_verification_status": "deterministic_check",
                    "rule_source_label": "Statement Duplicate Comparison",
                    "reviewer_status": "confirmed",
                },
                {
                    "finding_id": "f2",
                    "item_id": "item-3",
                    "row_numbers": [3],
                    "service_name": "MRI Brain Scan",
                    "issue_category": "unusual_price",
                    "severity": "medium",
                    "explanation": "Billed ₹12,000.00 vs illustrative benchmark ₹6,500.00.",
                    "original_amount": 12000.0,
                    "potential_disputed_amount": 5500.0,
                    "rule_verification_status": "illustrative_sample",
                    "rule_source_label": "Illustrative Sample Benchmark (INR, Unverified Market Price)",
                    "reviewer_status": "needs_review",
                },
                {
                    "finding_id": "f3",
                    "item_id": "item-4",
                    "row_numbers": [4],
                    "service_name": "CBC Panel",
                    "issue_category": "unusual_price",
                    "severity": "low",
                    "explanation": "Minor variance.",
                    "original_amount": 500.0,
                    "potential_disputed_amount": 50.0,
                    "rule_verification_status": "illustrative_sample",
                    "rule_source_label": "Illustrative Sample Benchmark",
                    "reviewer_status": "dismissed",
                },
            ],
            "insurance": {
                "coverage_status": "Partially Covered",
                "total_hospital_bill": 25850.0,
                "estimated_covered_amount": 20000.0,
                "estimated_non_covered_amount": 1750.0,
                "patient_payable_amount": 4100.0,
                "policy_complete": True,
                "breakdown": [
                    {
                        "item_id": "item-5",
                        "service_name": "Admission Kit & Registration Fee",
                        "billed_amount": 1750.0,
                        "coverage_status": "Not Covered",
                        "eligible_amount": 0.0,
                        "patient_payable": 1750.0,
                        "explanation": "Administrative fees are typically non-payable.",
                    }
                ],
            },
            "include_needs_review": True,
        }
        payload.update(overrides)
        return payload

    def test_generate_dispute_letter_with_audit_and_insurance(self) -> None:
        res = self.client.post("/api/disputes/generate", json=self._sample_generate_payload())
        self.assertEqual(res.status_code, 200)
        body = res.json()

        self.assertTrue(body["dispute_id"].startswith("DSP-"))
        self.assertEqual(body["status"], "Draft")
        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["currency_symbol"], "₹")
        self.assertEqual(body["generation_mode"], "structured_template")
        self.assertIn("no external llm api", body["generation_notice"].lower())

        # Dismissed finding (₹50) must be excluded -> 50.0 + 5500.0 = 5550.0
        self.assertEqual(len(body["disputed_items"]), 2)
        self.assertEqual(body["total_disputed_amount"], 5550.0)
        self.assertEqual(body["total_bill_amount"], 25850.0)

        # Verify required letter sections & safety constraints
        letter = body["letter_body"]
        self.assertIn("Apollo Care Hospital", letter)
        self.assertIn("ACH-2026-551", letter)
        self.assertIn("Aarav Sharma", letter)
        self.assertIn("₹25,850.00", letter)
        self.assertIn("₹5,550.00", letter)
        self.assertIn("Reviewer Confirmed Discrepancy", letter)
        self.assertIn("Potential Discrepancy (Unverified", letter)
        self.assertIn("does NOT indicate an official insurer rejection", letter)
        self.assertNotIn("fraud", letter.lower())
        self.assertIn("Request for Review of Hospital Bill", body["subject"])

    def test_missing_information_uses_editable_placeholders(self) -> None:
        res = self.client.post(
            "/api/disputes/generate",
            json={
                "header": {
                    "hospital_name": None,
                    "bill_number": None,
                    "bill_date": None,
                    "total_amount": None,
                },
                "patient": None,
                "findings": [],
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "Draft")
        self.assertEqual(body["total_disputed_amount"], 0.0)
        self.assertIn("hospital_name", body["missing_placeholders"])
        self.assertIn("bill_number", body["missing_placeholders"])
        self.assertIn("patient_name", body["missing_placeholders"])
        self.assertIn("[Hospital Name]", body["recipient"])
        self.assertIn("[Patient Full Name]", body["letter_body"])
        self.assertIn("[Bill Number]", body["letter_body"])
        self.assertIn("[Bill Date]", body["letter_body"])

    def test_empty_audit_findings_generates_valid_clarification_draft(self) -> None:
        res = self.client.post(
            "/api/disputes/generate",
            json=self._sample_generate_payload(findings=[]),
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["disputed_items"], [])
        self.assertEqual(body["total_disputed_amount"], 0.0)
        self.assertIn("No specific line-item anomalies were confirmed", body["letter_body"])

    def test_edit_draft_and_approve_workflow(self) -> None:
        create_res = self.client.post("/api/disputes/generate", json=self._sample_generate_payload())
        self.assertEqual(create_res.status_code, 200)
        dispute_id = create_res.json()["dispute_id"]

        get_res = self.client.get(f"/api/disputes/{dispute_id}")
        self.assertEqual(get_res.status_code, 200)
        self.assertEqual(get_res.json()["status"], "Draft")

        # Edit draft before approval (including updated disputed_items to test amount recalculation)
        updated_items = [create_res.json()["disputed_items"][0]]
        edit_res = self.client.put(
            f"/api/disputes/{dispute_id}",
            json={
                "subject": "Request for Review of Hospital Bill — Updated",
                "letter_body": create_res.json()["letter_body"] + "\nAdditional note: Please reply within 7 days.",
                "disputed_items": updated_items,
            },
        )
        self.assertEqual(edit_res.status_code, 200)
        self.assertEqual(edit_res.json()["total_disputed_amount"], 50.0)
        self.assertIn("Please reply within 7 days.", edit_res.json()["letter_body"])

        # Approve draft
        approve_res = self.client.post(
            f"/api/disputes/{dispute_id}/approve",
            json={"approved_by": "Aarav Sharma"},
        )
        self.assertEqual(approve_res.status_code, 200)
        self.assertEqual(approve_res.json()["status"], "Approved")
        self.assertEqual(approve_res.json()["approved_by"], "Aarav Sharma")
        self.assertIsNotNone(approve_res.json()["approved_at"])

        # Editing an Approved letter must be rejected
        locked_res = self.client.put(
            f"/api/disputes/{dispute_id}",
            json={"subject": "Attempt edit after approval"},
        )
        self.assertEqual(locked_res.status_code, 400)

    def test_pdf_download_and_multipage_pagination(self) -> None:
        many_findings = [
            {
                "finding_id": f"f-{i}",
                "item_id": f"item-{i}",
                "row_numbers": [i],
                "service_name": f"Hospital Medicine / Diagnostic Service Item {i}",
                "issue_category": "unusual_price",
                "severity": "medium",
                "explanation": "Billed unit price exceeds illustrative benchmark; request itemized tariff clarification.",
                "original_amount": 1500.0,
                "potential_disputed_amount": 500.0,
                "rule_verification_status": "illustrative_sample",
                "rule_source_label": "Illustrative Sample Benchmark",
                "reviewer_status": "confirmed",
            }
            for i in range(1, 17)
        ]

        create_res = self.client.post(
            "/api/disputes/generate",
            json=self._sample_generate_payload(findings=many_findings),
        )
        self.assertEqual(create_res.status_code, 200)
        dispute_id = create_res.json()["dispute_id"]
        self.assertEqual(create_res.json()["total_disputed_amount"], 8000.0)

        pdf_res = self.client.get(f"/api/disputes/{dispute_id}/download")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers["content-type"], "application/pdf")
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))

        doc = pymupdf.open(stream=pdf_res.content, filetype="pdf")
        try:
            self.assertGreaterEqual(len(doc), 2)
            full_text = "\n".join(page.get_text("text") for page in doc)
            self.assertIn("Apollo Care Hospital", full_text)
            self.assertIn("₹8,000.00", full_text)
            self.assertIn("Page 1 of", full_text)
            self.assertIn(f"Page {len(doc)} of {len(doc)}", full_text)
        finally:
            doc.close()

    def test_unknown_dispute_returns_404(self) -> None:
        res = self.client.get("/api/disputes/DSP-DOESNOTEXIST")
        self.assertEqual(res.status_code, 404)


if __name__ == "__main__":
    unittest.main()
