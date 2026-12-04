"""Comprehensive tests for the Insurance Coverage Verification module (Task 5)."""

import unittest

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

from fastapi.testclient import TestClient

from app.main import app


class InsuranceCoverageTests(unittest.TestCase):
    """Test suite for /api/insurance endpoints and coverage calculations."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _base_policy(self, **overrides) -> dict:
        policy = {
            "provider_name": "Star Health Insurance (Illustrative Sample)",
            "policy_number": "POL-2026-9910",
            "policy_type": "Family Floater",
            "sum_insured": 100000.0,
            "policy_start_date": "2023-01-01",
            "policy_expiry_date": "2027-01-01",
            "network_status": "in_network",
            "copay_percentage": 10.0,
            "deductible_amount": 2000.0,
            "pre_auth_confirmed": True,
            "is_emergency": False,
        }
        policy.update(overrides)
        return policy

    def _assert_bill_balance_identity(self, summary: dict) -> None:
        """Verify total_hospital_bill == covered + non_covered + patient_payable without double counting."""
        reconstructed = round(
            summary["estimated_covered_amount"]
            + summary["estimated_non_covered_amount"]
            + summary["patient_payable_amount"],
            2,
        )
        self.assertEqual(summary["total_hospital_bill"], reconstructed)

    def test_get_insurance_providers_returns_inr_and_illustrative_profiles(self) -> None:
        res = self.client.get("/api/insurance/providers")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["currency_symbol"], "₹")
        self.assertGreaterEqual(len(body["providers"]), 4)
        self.assertTrue(all(p["is_sample_profile"] for p in body["providers"]))
        self.assertIn("not represent live insurer integrations", body["policy_rules_notice"].lower())

    def test_policy_validation_and_date_ordering(self) -> None:
        valid_res = self.client.post("/api/insurance/policy", json=self._base_policy())
        self.assertEqual(valid_res.status_code, 200)
        self.assertTrue(valid_res.json()["is_complete"])
        self.assertEqual(valid_res.json()["missing_fields"], [])

        invalid_dates_res = self.client.post(
            "/api/insurance/policy",
            json=self._base_policy(
                policy_start_date="2026-10-01",
                policy_expiry_date="2026-01-01",
            ),
        )
        self.assertEqual(invalid_dates_res.status_code, 422)

    def test_coverage_calculations_exclusions_deductible_and_copay(self) -> None:
        # Covered items: Consultation (₹1,000) + CBC (₹1,000) + MRI (₹10,000) = ₹12,000 raw eligible
        # Non-covered item: Admission Kit & Registration Fee (₹1,000) -> Not Covered
        # Total Bill = ₹13,000
        # Deductible = ₹2,000 -> after deductible = ₹10,000
        # Co-pay 10% = ₹1,000 -> estimated covered = ₹9,000
        # Patient payable (cost-sharing on covered items) = ₹2,000 + ₹1,000 = ₹3,000
        # Identity: 9,000 + 1,000 + 3,000 == 13,000
        # Remaining balance = ₹1,00,000 - ₹9,000 = ₹91,000
        payload = {
            "policy": self._base_policy(),
            "header": {
                "hospital_name": "Apollo Care Hospital",
                "bill_number": "ACH-101",
                "bill_date": "2026-11-20",
                "total_amount": 13000.0,
            },
            "line_items": [
                {
                    "item_id": "i1",
                    "service_name": "General Medicine Consultation",
                    "quantity": 1,
                    "unit_price": 1000.0,
                    "total_amount": 1000.0,
                },
                {
                    "item_id": "i2",
                    "service_name": "Complete Blood Count (CBC)",
                    "quantity": 2,
                    "unit_price": 500.0,
                    "total_amount": 1000.0,
                },
                {
                    "item_id": "i3",
                    "service_name": "MRI Brain Scan",
                    "quantity": 1,
                    "unit_price": 10000.0,
                    "total_amount": 10000.0,
                },
                {
                    "item_id": "i4",
                    "service_name": "Admission Kit & Registration Fee",
                    "quantity": 1,
                    "unit_price": 1000.0,
                    "total_amount": 1000.0,
                },
            ],
        }
        res = self.client.post("/api/insurance/check", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()

        self.assertEqual(body["currency"], "INR")
        self.assertEqual(body["currency_symbol"], "₹")
        self.assertIn("estimated coverage only", body["disclaimer"].lower())
        self.assertNotIn("guaranteed", body["disclaimer"].lower())

        s = body["summary"]
        self.assertEqual(s["total_hospital_bill"], 13000.0)
        self.assertEqual(s["deductible_applied"], 2000.0)
        self.assertEqual(s["copay_applied"], 1000.0)
        self.assertEqual(s["estimated_covered_amount"], 9000.0)
        self.assertEqual(s["estimated_non_covered_amount"], 1000.0)
        self.assertEqual(s["patient_payable_amount"], 3000.0)
        self.assertEqual(s["remaining_insurance_balance"], 91000.0)
        self.assertEqual(s["coverage_status"], "Partially Covered")
        self._assert_bill_balance_identity(s)

        excl_row = next(r for r in body["breakdown"] if r["item_id"] == "i4")
        self.assertEqual(excl_row["coverage_status"], "Not Covered")
        self.assertEqual(excl_row["eligible_amount"], 0.0)
        self.assertEqual(excl_row["patient_payable"], 1000.0)

    def test_688_rupee_5_item_bill_calculations_and_statuses(self) -> None:
        """Regression test for a 5-item ₹688.00 bill across deductible and co-pay scenarios."""
        five_items = [
            {"item_id": "1", "service_name": "General Medicine Consultation", "quantity": 1, "unit_price": 200.0, "total_amount": 200.0},
            {"item_id": "2", "service_name": "Complete Blood Count (CBC)", "quantity": 1, "unit_price": 150.0, "total_amount": 150.0},
            {"item_id": "3", "service_name": "IV Normal Saline 500ml", "quantity": 1, "unit_price": 120.0, "total_amount": 120.0},
            {"item_id": "4", "service_name": "Cefotaxime 1g Injection", "quantity": 1, "unit_price": 118.0, "total_amount": 118.0},
            {"item_id": "5", "service_name": "Paracetamol 500mg Tablet", "quantity": 10, "unit_price": 10.0, "total_amount": 100.0},
        ]

        # Scenario A: ₹0 deductible, 10% co-pay, ₹5,00,000 sum insured
        res_a = self.client.post(
            "/api/insurance/check",
            json={
                "policy": self._base_policy(sum_insured=500000.0, deductible_amount=0.0, copay_percentage=10.0),
                "header": {"hospital_name": "City Care Hospital", "bill_date": "2026-11-20", "total_amount": 688.0},
                "line_items": five_items,
            },
        )
        self.assertEqual(res_a.status_code, 200)
        body_a = res_a.json()
        s_a = body_a["summary"]
        self.assertEqual(s_a["total_hospital_bill"], 688.0)
        self.assertEqual(s_a["deductible_applied"], 0.0)
        self.assertEqual(s_a["copay_applied"], 68.8)
        self.assertEqual(s_a["estimated_covered_amount"], 619.2)
        self.assertEqual(s_a["estimated_non_covered_amount"], 0.0)
        self.assertEqual(s_a["patient_payable_amount"], 68.8)
        self.assertEqual(s_a["remaining_insurance_balance"], 499380.8)
        self.assertEqual(s_a["coverage_status"], "Partially Covered")
        self._assert_bill_balance_identity(s_a)
        self.assertEqual(round(sum(r["eligible_amount"] for r in body_a["breakdown"]), 2), 619.2)
        for row in body_a["breakdown"]:
            self.assertGreater(row["eligible_amount"], 0.0)
            self.assertEqual(row["coverage_status"], "Partially Covered")

        # Scenario B: ₹500 deductible, 10% co-pay -> after deductible = ₹188, 10% copay = ₹18.80 -> covered = ₹169.20
        res_b = self.client.post(
            "/api/insurance/check",
            json={
                "policy": self._base_policy(sum_insured=500000.0, deductible_amount=500.0, copay_percentage=10.0),
                "header": {"hospital_name": "City Care Hospital", "bill_date": "2026-11-20", "total_amount": 688.0},
                "line_items": five_items,
            },
        )
        self.assertEqual(res_b.status_code, 200)
        body_b = res_b.json()
        s_b = body_b["summary"]
        self.assertEqual(s_b["deductible_applied"], 500.0)
        self.assertEqual(s_b["copay_applied"], 18.8)
        self.assertEqual(s_b["estimated_covered_amount"], 169.2)
        self.assertEqual(s_b["estimated_non_covered_amount"], 0.0)
        self.assertEqual(s_b["patient_payable_amount"], 518.8)
        self.assertEqual(s_b["remaining_insurance_balance"], 499830.8)
        self._assert_bill_balance_identity(s_b)
        self.assertEqual(round(sum(r["eligible_amount"] for r in body_b["breakdown"]), 2), 169.2)
        for row in body_b["breakdown"]:
            self.assertGreater(row["eligible_amount"], 0.0)
            self.assertEqual(row["coverage_status"], "Partially Covered")

        # Scenario C: Deductible (₹2,000) > ₹688 bill -> ₹0.00 covered, statuses MUST be Not Covered (never Partially Covered with ₹0.00)
        res_c = self.client.post(
            "/api/insurance/check",
            json={
                "policy": self._base_policy(sum_insured=500000.0, deductible_amount=2000.0, copay_percentage=10.0),
                "header": {"hospital_name": "City Care Hospital", "bill_date": "2026-11-20", "total_amount": 688.0},
                "line_items": five_items,
            },
        )
        self.assertEqual(res_c.status_code, 200)
        body_c = res_c.json()
        s_c = body_c["summary"]
        self.assertEqual(s_c["deductible_applied"], 688.0)
        self.assertEqual(s_c["copay_applied"], 0.0)
        self.assertEqual(s_c["estimated_covered_amount"], 0.0)
        self.assertEqual(s_c["estimated_non_covered_amount"], 0.0)
        self.assertEqual(s_c["patient_payable_amount"], 688.0)
        self.assertEqual(s_c["remaining_insurance_balance"], 500000.0)
        self.assertEqual(s_c["coverage_status"], "Not Covered")
        self._assert_bill_balance_identity(s_c)
        for row in body_c["breakdown"]:
            self.assertEqual(row["eligible_amount"], 0.0)
            self.assertEqual(row["patient_payable"], row["billed_amount"])
            self.assertEqual(row["coverage_status"], "Not Covered")

    def test_initial_and_specific_waiting_periods(self) -> None:
        payload = {
            "policy": self._base_policy(
                policy_start_date="2026-11-10",
                policy_expiry_date="2027-11-09",
                is_emergency=False,
            ),
            "header": {"bill_date": "2026-11-20"},
            "line_items": [
                {
                    "item_id": "i1",
                    "service_name": "General Medicine Consultation",
                    "quantity": 1,
                    "unit_price": 800.0,
                    "total_amount": 800.0,
                }
            ],
        }
        res = self.client.post("/api/insurance/check", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["summary"]["coverage_status"], "Requires Manual Verification")
        self.assertEqual(body["summary"]["estimated_covered_amount"], 0.0)
        self._assert_bill_balance_identity(body["summary"])
        wait_check = next(c for c in body["checks"] if c["check_key"] == "waiting_period")
        self.assertEqual(wait_check["status"], "warning")

        spec_payload = {
            "policy": self._base_policy(
                policy_start_date="2026-05-01",
                policy_expiry_date="2027-04-30",
            ),
            "header": {"bill_date": "2026-11-20"},
            "line_items": [
                {
                    "item_id": "i1",
                    "service_name": "Total Knee Replacement Surgery",
                    "quantity": 1,
                    "unit_price": 150000.0,
                    "total_amount": 150000.0,
                }
            ],
        }
        spec_res = self.client.post("/api/insurance/check", json=spec_payload)
        self.assertEqual(spec_res.status_code, 200)
        self.assertEqual(spec_res.json()["breakdown"][0]["coverage_status"], "Requires Manual Verification")

    def test_insufficient_sum_insured(self) -> None:
        payload = {
            "policy": self._base_policy(
                sum_insured=5000.0,
                copay_percentage=0.0,
                deductible_amount=0.0,
            ),
            "header": {"bill_date": "2026-11-20"},
            "line_items": [
                {
                    "item_id": "i1",
                    "service_name": "MRI Brain Scan",
                    "quantity": 1,
                    "unit_price": 12000.0,
                    "total_amount": 12000.0,
                }
            ],
        }
        res = self.client.post("/api/insurance/check", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        s = body["summary"]
        self.assertEqual(s["estimated_covered_amount"], 5000.0)
        self.assertEqual(s["estimated_non_covered_amount"], 0.0)
        self.assertEqual(s["patient_payable_amount"], 7000.0)
        self.assertEqual(s["remaining_insurance_balance"], 0.0)
        self.assertEqual(s["sum_insured_shortfall"], 7000.0)
        self.assertEqual(s["coverage_status"], "Partially Covered")
        self._assert_bill_balance_identity(s)

    def test_missing_policy_information_requires_manual_verification(self) -> None:
        payload = {
            "policy": {
                "provider_name": None,
                "policy_number": None,
                "policy_type": "Not Specified",
                "sum_insured": None,
                "policy_start_date": None,
                "policy_expiry_date": None,
                "network_status": "unknown",
                "copay_percentage": 0.0,
                "deductible_amount": 0.0,
            },
            "header": {"bill_date": "2026-11-20"},
            "line_items": [
                {
                    "item_id": "i1",
                    "service_name": "Complete Blood Count (CBC)",
                    "quantity": 1,
                    "unit_price": 450.0,
                    "total_amount": 450.0,
                }
            ],
        }
        res = self.client.post("/api/insurance/check", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertFalse(body["policy_complete"])
        self.assertIn("sum_insured", body["missing_policy_fields"])
        self.assertEqual(body["summary"]["coverage_status"], "Requires Manual Verification")
        self.assertEqual(body["summary"]["estimated_covered_amount"], 0.0)
        self.assertEqual(body["summary"]["estimated_non_covered_amount"], 450.0)
        self.assertEqual(body["summary"]["patient_payable_amount"], 0.0)
        self._assert_bill_balance_identity(body["summary"])
        self.assertEqual(body["breakdown"][0]["coverage_status"], "Requires Manual Verification")

    def test_expired_policy_marks_not_covered(self) -> None:
        payload = {
            "policy": self._base_policy(
                policy_start_date="2024-01-01",
                policy_expiry_date="2025-12-31",
            ),
            "header": {"bill_date": "2026-11-20"},
            "line_items": [
                {
                    "item_id": "i1",
                    "service_name": "General Medicine Consultation",
                    "quantity": 1,
                    "unit_price": 800.0,
                    "total_amount": 800.0,
                }
            ],
        }
        res = self.client.post("/api/insurance/check", json=payload)
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["summary"]["coverage_status"], "Not Covered")
        self.assertEqual(body["summary"]["estimated_covered_amount"], 0.0)
        self.assertEqual(body["summary"]["estimated_non_covered_amount"], 800.0)
        self.assertEqual(body["summary"]["patient_payable_amount"], 0.0)
        self._assert_bill_balance_identity(body["summary"])

    def test_manual_reviewer_coverage_override_recalculates_totals(self) -> None:
        policy = self._base_policy(copay_percentage=0.0, deductible_amount=0.0)
        initial_res = self.client.post(
            "/api/insurance/check",
            json={
                "policy": policy,
                "header": {"bill_date": "2026-11-20"},
                "line_items": [
                    {
                        "item_id": "i1",
                        "service_name": "General Medicine Consultation",
                        "quantity": 1,
                        "unit_price": 1000.0,
                        "total_amount": 1000.0,
                    },
                    {
                        "item_id": "i2",
                        "service_name": "Admission Kit & Registration Fee",
                        "quantity": 1,
                        "unit_price": 500.0,
                        "total_amount": 500.0,
                    },
                ],
            },
        )
        self.assertEqual(initial_res.status_code, 200)
        initial_body = initial_res.json()
        self.assertEqual(initial_body["summary"]["estimated_covered_amount"], 1000.0)

        review_res = self.client.post(
            "/api/insurance/review",
            json={
                "policy": policy,
                "header": {"bill_date": "2026-11-20"},
                "breakdown": initial_body["breakdown"],
                "overrides": [
                    {"item_id": "i1", "coverage_status": "Not Covered"},
                    {"item_id": "i2", "coverage_status": "Covered"},
                ],
            },
        )
        self.assertEqual(review_res.status_code, 200)
        review_body = review_res.json()
        self.assertEqual(review_body["summary"]["estimated_covered_amount"], 500.0)
        self.assertEqual(review_body["summary"]["estimated_non_covered_amount"], 1000.0)
        self.assertEqual(review_body["summary"]["patient_payable_amount"], 0.0)
        self._assert_bill_balance_identity(review_body["summary"])
        row_i2 = next(r for r in review_body["breakdown"] if r["item_id"] == "i2")
        self.assertTrue(row_i2["reviewer_overridden"])
        self.assertEqual(row_i2["coverage_status"], "Covered")

        # Verify deductible & co-pay are not double-applied on override
        ded_policy = self._base_policy(copay_percentage=10.0, deductible_amount=2000.0)
        ded_init = self.client.post(
            "/api/insurance/check",
            json={
                "policy": ded_policy,
                "header": {"bill_date": "2026-11-20"},
                "line_items": [
                    {"item_id": "m1", "service_name": "MRI Brain Scan", "quantity": 1, "unit_price": 12000.0, "total_amount": 12000.0},
                    {"item_id": "m2", "service_name": "Admission Kit", "quantity": 1, "unit_price": 1000.0, "total_amount": 1000.0},
                ],
            },
        ).json()
        self.assertEqual(ded_init["summary"]["estimated_covered_amount"], 9000.0)

        ded_rev = self.client.post(
            "/api/insurance/review",
            json={
                "policy": ded_policy,
                "header": {"bill_date": "2026-11-20"},
                "breakdown": ded_init["breakdown"],
                "overrides": [{"item_id": "m2", "coverage_status": "Covered"}],
            },
        ).json()
        self.assertEqual(ded_rev["summary"]["estimated_covered_amount"], 9900.0)
        self.assertEqual(ded_rev["summary"]["estimated_non_covered_amount"], 0.0)
        self.assertEqual(ded_rev["summary"]["patient_payable_amount"], 3100.0)
        self._assert_bill_balance_identity(ded_rev["summary"])


if __name__ == "__main__":
    unittest.main()
