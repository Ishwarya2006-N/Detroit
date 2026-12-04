"""Comprehensive tests for the MediAudit AI hospital bill auditing engine (INR / ₹)."""

import unittest

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

from fastapi.testclient import TestClient

from app.main import app
from app.services.audit_service import format_inr, normalize_service_name


class AuditEngineTests(unittest.TestCase):
    """Test suite for /api/audit endpoints, INR formatting, and auditing rules."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_indian_currency_formatting(self) -> None:
        self.assertEqual(format_inr(0), "₹0.00")
        self.assertEqual(format_inr(800), "₹800.00")
        self.assertEqual(format_inr(6500), "₹6,500.00")
        self.assertEqual(format_inr(124500.5), "₹1,24,500.50")
        self.assertEqual(format_inr(1234567.89), "₹12,34,567.89")

    def test_get_audit_rules_uses_inr_and_labels_unverified_indian_benchmarks(self) -> None:
        res = self.client.get("/api/audit/rules")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["default_currency"], "INR")
        self.assertEqual(body["currency_symbol"], "₹")
        self.assertIn("not verified", body["default_rules_notice"].lower())
        self.assertGreaterEqual(len(body["reference_prices"]), 5)
        self.assertTrue(all(r["currency"] == "INR" for r in body["reference_prices"]))
        self.assertTrue(
            all(r["verification_status"] == "illustrative_sample" for r in body["reference_prices"])
        )

    def test_service_name_normalization(self) -> None:
        self.assertEqual(
            normalize_service_name("1. Paracetamol 500 mg Tablets"),
            normalize_service_name("paracetamol 500mg tab"),
        )
        self.assertEqual(
            normalize_service_name("Cefotaxime 1g Injection"),
            normalize_service_name("cefotaxime 1g inj"),
        )

    def test_duplicate_price_quantity_and_coverage_audit_in_inr(self) -> None:
        # Benchmarks in audit_rules.json:
        # Paracetamol reference = ₹5.00
        # MRI Brain Scan reference = ₹6,500.00 (1.5x threshold = ₹9,750.00, imaging max qty = 1)
        payload = {
            "header": {
                "hospital_name": "Metro Care Hospital",
                "bill_number": "MC-7741",
                "bill_date": "2026-11-25",
                "total_amount": 25850.0,
            },
            "line_items": [
                {
                    "item_id": "item-1",
                    "service_name": "Paracetamol 500mg Tablets",
                    "quantity": 10,
                    "unit_price": 5.0,
                    "total_amount": 50.0,
                },
                {
                    "item_id": "item-2",
                    "service_name": "paracetamol 500 mg tab",
                    "quantity": 10,
                    "unit_price": 5.0,
                    "total_amount": 50.0,
                },
                {
                    "item_id": "item-3",
                    "service_name": "MRI Brain Scan",
                    "quantity": 2,
                    "unit_price": 12000.0,
                    "total_amount": 24000.0,
                },
                {
                    "item_id": "item-4",
                    "service_name": "Admission Kit & Registration Fee",
                    "quantity": 1,
                    "unit_price": 1750.0,
                    "total_amount": 1750.0,
                },
            ],
        }

        res = self.client.post("/api/audit/run", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()

        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["currency_symbol"], "₹")
        self.assertTrue(body["uses_unverified_sample_rules"])
        self.assertEqual(body["summary"]["total_line_items_audited"], 4)
        self.assertGreaterEqual(body["summary"]["total_findings"], 4)

        categories = {f["issue_category"] for f in body["findings"]}
        self.assertEqual(
            categories,
            {"duplicate_charge", "unusual_price", "excess_quantity", "non_covered_item"},
        )

        # Ensure neutral non-accusatory language and ₹ formatting (never $)
        for finding in body["findings"]:
            self.assertNotIn("fraud", finding["explanation"].lower())
            self.assertNotIn("$", finding["explanation"])
            self.assertNotIn("usd", finding["explanation"].lower())
            self.assertEqual(finding["reviewer_status"], "needs_review")

        # Duplicate finding checks
        dup = next(f for f in body["findings"] if f["issue_category"] == "duplicate_charge")
        self.assertEqual(dup["severity"], "high")
        self.assertEqual(dup["potential_disputed_amount"], 50.0)
        self.assertIn("₹5.00", dup["explanation"])
        self.assertEqual(dup["row_numbers"], [1, 2])

        # Unusual price finding checks (MRI ₹12,000 vs ₹6,500 benchmark * 2 qty = ₹11,000 variance)
        price_f = next(f for f in body["findings"] if f["issue_category"] == "unusual_price")
        self.assertEqual(price_f["rule_verification_status"], "illustrative_sample")
        self.assertEqual(price_f["potential_disputed_amount"], 11000.0)
        self.assertIn("₹12,000.00", price_f["explanation"])
        self.assertIn("₹6,500.00", price_f["explanation"])

        # Excess quantity finding checks (MRI qty 2 > max 1 -> 1 * ₹12,000 = ₹12,000)
        qty_f = next(f for f in body["findings"] if f["issue_category"] == "excess_quantity")
        self.assertEqual(qty_f["severity"], "high")
        self.assertEqual(qty_f["potential_disputed_amount"], 12000.0)

        # Non-covered item finding checks
        cov_f = next(f for f in body["findings"] if f["issue_category"] == "non_covered_item")
        self.assertEqual(cov_f["potential_disputed_amount"], 1750.0)
        self.assertEqual(cov_f["rule_verification_status"], "illustrative_sample")

    def test_verified_reference_price_override_and_custom_quantity_limit(self) -> None:
        payload = {
            "header": {
                "hospital_name": "Verified Benchmark Hospital",
                "bill_number": "VB-100",
                "bill_date": "2026-11-26",
            },
            "line_items": [
                {
                    "item_id": "item-1",
                    "service_name": "Custom Therapy Session",
                    "quantity": 6,
                    "unit_price": 2000.0,
                    "total_amount": 12000.0,
                }
            ],
            "rule_overrides": {
                "global_max_quantity": 4,
                "reference_prices": [
                    {
                        "rule_id": "verified-therapy",
                        "canonical_name": "Custom Therapy Session",
                        "aliases": ["custom therapy session"],
                        "reference_unit_price": 1000.0,
                        "max_expected_multiplier": 1.5,
                        "currency": "INR",
                        "verification_status": "verified_reference",
                        "source_label": "Verified Payer Fee Schedule (INR)",
                    }
                ],
                "quantity_rules": [],
                "coverage_rules": [],
            },
        }

        res = self.client.post("/api/audit/run", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertFalse(body["uses_unverified_sample_rules"])

        price_f = next(f for f in body["findings"] if f["issue_category"] == "unusual_price")
        self.assertEqual(price_f["rule_verification_status"], "verified_reference")
        self.assertEqual(price_f["rule_source_label"], "Verified Payer Fee Schedule (INR)")
        self.assertEqual(price_f["potential_disputed_amount"], 6000.0)

        qty_f = next(f for f in body["findings"] if f["issue_category"] == "excess_quantity")
        self.assertEqual(qty_f["potential_disputed_amount"], 4000.0)

    def test_arithmetic_mismatch_flagged_in_inr(self) -> None:
        payload = {
            "header": {"hospital_name": "Test Clinic"},
            "line_items": [
                {
                    "item_id": "item-1",
                    "service_name": "Standard Lab Panel",
                    "quantity": 2,
                    "unit_price": 500.0,
                    "total_amount": 1750.0,
                }
            ],
        }
        res = self.client.post("/api/audit/run", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        math_f = next(f for f in body["findings"] if f["rule_id"] == "arithmetic-consistency")
        self.assertEqual(math_f["potential_disputed_amount"], 750.0)
        self.assertEqual(math_f["severity"], "high")
        self.assertIn("₹750.00", math_f["explanation"])

    def test_clean_bill_returns_zero_findings(self) -> None:
        payload = {
            "header": {"hospital_name": "Clean Care Hospital", "total_amount": 800.0},
            "line_items": [
                {
                    "item_id": "item-1",
                    "service_name": "General Medicine Consultation",
                    "quantity": 1,
                    "unit_price": 800.0,
                    "total_amount": 800.0,
                }
            ],
        }
        res = self.client.post("/api/audit/run", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["summary"]["total_findings"], 0)
        self.assertEqual(body["summary"]["flagged_item_count"], 0)
        self.assertEqual(body["summary"]["potential_disputed_amount"], 0.0)
        self.assertEqual(body["findings"], [])

    def test_reviewer_decision_summary_endpoint(self) -> None:
        res = self.client.post(
            "/api/audit/review-summary",
            json={
                "findings": [
                    {"finding_id": "f1", "potential_disputed_amount": 12000.0, "reviewer_status": "confirmed"},
                    {"finding_id": "f2", "potential_disputed_amount": 4500.0, "reviewer_status": "dismissed"},
                    {"finding_id": "f3", "potential_disputed_amount": 1750.0, "reviewer_status": "needs_review"},
                ]
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["confirmed_count"], 1)
        self.assertEqual(body["dismissed_count"], 1)
        self.assertEqual(body["needs_review_count"], 1)
        self.assertEqual(body["confirmed_disputed_amount"], 12000.0)
        self.assertEqual(body["active_disputed_amount"], 13750.0)

    def test_rejects_empty_line_items_and_negative_values(self) -> None:
        empty_res = self.client.post(
            "/api/audit/run",
            json={"header": {}, "line_items": []},
        )
        self.assertEqual(empty_res.status_code, 422)

        neg_res = self.client.post(
            "/api/audit/run",
            json={
                "header": {},
                "line_items": [
                    {
                        "item_id": "item-1",
                        "service_name": "X-Ray",
                        "quantity": -1,
                        "unit_price": 550.0,
                        "total_amount": 550.0,
                    }
                ],
            },
        )
        self.assertEqual(neg_res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
