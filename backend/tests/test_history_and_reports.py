"""Comprehensive tests for Task 7: Audit History and Audit Reports (PDF/CSV/INR)."""

import csv
import io
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

from app.main import app
from app.services.history_service import clear_audit_history


class HistoryAndReportsTests(unittest.TestCase):
    """Test suite for /api/history and /api/reports endpoints."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def setUp(self) -> None:
        clear_audit_history()

    def tearDown(self) -> None:
        clear_audit_history()

    def _run_sample_audit(
        self,
        hospital_name: str | None = "Apollo Care Hospital",
        bill_number: str | None = "ACH-2026-101",
        bill_date: str | None = "2026-11-28",
        total_amount: float = 12800.0,
        items: list[dict] | None = None,
    ) -> dict:
        if items is None:
            items = [
                {
                    "item_id": "i1",
                    "service_name": "MRI Brain Scan",
                    "quantity": 1,
                    "unit_price": 12000.0,
                    "total_amount": 12000.0,
                },
                {
                    "item_id": "i2",
                    "service_name": "General Medicine Consultation",
                    "quantity": 1,
                    "unit_price": 800.0,
                    "total_amount": 800.0,
                },
            ]
        res = self.client.post(
            "/api/audit/run",
            json={
                "header": {
                    "hospital_name": hospital_name,
                    "bill_number": bill_number,
                    "bill_date": bill_date,
                    "total_amount": total_amount,
                },
                "line_items": items,
            },
        )
        self.assertEqual(res.status_code, 200)
        return res.json()

    def test_empty_history_and_reports_do_not_include_preview_data(self) -> None:
        hist = self.client.get("/api/history")
        self.assertEqual(hist.status_code, 200)
        self.assertEqual(hist.json()["total_count"], 0)
        self.assertEqual(hist.json()["records"], [])
        notice_lower = hist.json()["storage_notice"].lower()
        self.assertTrue("postgresql" in notice_lower or "sqlite" in notice_lower)

        rep_sum = self.client.get("/api/reports/summary")
        self.assertEqual(rep_sum.status_code, 200)
        s = rep_sum.json()
        self.assertEqual(s["currency"], "INR")
        self.assertEqual(s["currency_symbol"], "₹")
        self.assertEqual(s["total_bills_audited"], 0)
        self.assertEqual(s["total_billed_amount"], 0.0)
        self.assertEqual(s["total_flagged_findings"], 0)
        self.assertEqual(s["total_potential_disputed_amount"], 0.0)

        missing_detail = self.client.get("/api/history/AUD-NOTFOUND")
        self.assertEqual(missing_detail.status_code, 404)

    def test_history_recording_details_reviewer_sync_and_dispute_link(self) -> None:
        audit = self._run_sample_audit()
        audit_id = audit["audit_id"]
        self.assertIsNotNone(audit_id)

        # Fetch list & detail
        list_res = self.client.get("/api/history")
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.json()["total_count"], 1)
        rec = list_res.json()["records"][0]
        self.assertEqual(rec["audit_id"], audit_id)
        self.assertEqual(rec["audit_status"], "Pending Review")
        self.assertEqual(rec["dispute_status"], "Not Generated")
        self.assertFalse(rec["is_sample_preview"])

        detail_res = self.client.get(f"/api/history/{audit_id}")
        self.assertEqual(detail_res.status_code, 200)
        self.assertEqual(len(detail_res.json()["findings"]), 1)

        # Confirm finding via review-summary -> history updates to Confirmed
        finding = audit["findings"][0]
        rev_res = self.client.post(
            "/api/audit/review-summary",
            json={
                "audit_id": audit_id,
                "findings": [
                    {
                        "finding_id": finding["finding_id"],
                        "potential_disputed_amount": finding["potential_disputed_amount"],
                        "reviewer_status": "confirmed",
                    }
                ],
            },
        )
        self.assertEqual(rev_res.status_code, 200)

        updated_rec = self.client.get(f"/api/history/{audit_id}").json()
        self.assertEqual(updated_rec["confirmed_findings_count"], 1)
        self.assertEqual(updated_rec["needs_review_findings_count"], 0)
        self.assertEqual(updated_rec["confirmed_disputed_amount"], 5500.0)
        self.assertEqual(updated_rec["audit_status"], "Reviewed - Discrepancies Confirmed")

        # Generate dispute letter & approve -> dispute status syncs to history
        disp = self.client.post(
            "/api/disputes/generate",
            json={
                "audit_id": audit_id,
                "header": audit["header"],
                "findings": [
                    {**finding, "reviewer_status": "confirmed"},
                ],
            },
        ).json()
        after_draft = self.client.get(f"/api/history/{audit_id}").json()
        self.assertEqual(after_draft["dispute_id"], disp["dispute_id"])
        self.assertEqual(after_draft["dispute_status"], "Draft")

        self.client.post(f"/api/disputes/{disp['dispute_id']}/approve", json={"approved_by": "Reviewer"})
        after_approve = self.client.get(f"/api/history/{audit_id}").json()
        self.assertEqual(after_approve["dispute_status"], "Approved")

    def test_search_date_status_filters_and_summary_calculations(self) -> None:
        self._run_sample_audit(hospital_name="Apollo Care Hospital", bill_number="ACH-101", total_amount=12800.0)
        self._run_sample_audit(
            hospital_name="Metro City Clinic",
            bill_number="MCC-202",
            total_amount=800.0,
            items=[
                {
                    "item_id": "c1",
                    "service_name": "General Medicine Consultation",
                    "quantity": 1,
                    "unit_price": 800.0,
                    "total_amount": 800.0,
                }
            ],
        )

        # Search by hospital
        search_hosp = self.client.get("/api/history", params={"search": "Metro"})
        self.assertEqual(search_hosp.json()["total_count"], 1)
        self.assertEqual(search_hosp.json()["records"][0]["bill_number"], "MCC-202")

        # Search by bill number
        search_bill = self.client.get("/api/history", params={"search": "ACH-101"})
        self.assertEqual(search_bill.json()["total_count"], 1)

        # Filter by status
        clean_only = self.client.get("/api/history", params={"audit_status": "Completed - No Issues"})
        self.assertEqual(clean_only.json()["total_count"], 1)
        self.assertEqual(clean_only.json()["records"][0]["hospital_name"], "Metro City Clinic")

        # Date filter (today passes, future start_date excludes)
        today_iso = date.today().isoformat()
        today_res = self.client.get("/api/history", params={"start_date": today_iso, "end_date": today_iso})
        self.assertEqual(today_res.json()["total_count"], 2)

        future_res = self.client.get("/api/history", params={"start_date": "2099-01-01"})
        self.assertEqual(future_res.json()["total_count"], 0)

        # Summary calculations across both audits
        rep_sum = self.client.get("/api/reports/summary").json()
        self.assertEqual(rep_sum["total_bills_audited"], 2)
        self.assertEqual(rep_sum["total_billed_amount"], 13600.0)
        self.assertEqual(rep_sum["total_flagged_findings"], 1)
        self.assertEqual(rep_sum["total_potential_disputed_amount"], 5500.0)
        self.assertEqual(rep_sum["audit_status_distribution"]["Pending Review"], 1)
        self.assertEqual(rep_sum["audit_status_distribution"]["Completed - No Issues"], 1)

    def test_csv_and_pdf_exports_with_inr_and_empty_fields(self) -> None:
        # Include one record with missing hospital/bill fields to verify empty handling in CSV/PDF
        self._run_sample_audit(hospital_name="Sunrise Medical Center", bill_number="SMC-55", total_amount=12000.0, items=[
            {"item_id": "1", "service_name": "MRI Brain Scan", "quantity": 1, "unit_price": 12000.0, "total_amount": 12000.0}
        ])
        self._run_sample_audit(hospital_name=None, bill_number=None, bill_date=None, total_amount=800.0, items=[
            {"item_id": "2", "service_name": "General Medicine Consultation", "quantity": 1, "unit_price": 800.0, "total_amount": 800.0}
        ])

        # CSV export verification
        csv_res = self.client.get("/api/reports/export/csv")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("text/csv", csv_res.headers["content-type"])
        rows = list(csv.DictReader(io.StringIO(csv_res.content.decode("utf-8"))))
        self.assertEqual(len(rows), 2)
        smc_row = next(r for r in rows if r["Bill Number"] == "SMC-55")
        self.assertEqual(smc_row["Hospital Name"], "Sunrise Medical Center")
        self.assertEqual(smc_row["Total Bill Amount (INR)"], "12000.00")
        self.assertEqual(smc_row["Potential Disputed Amount (INR)"], "5500.00")
        empty_row = next(r for r in rows if r["Bill Number"] == "")
        self.assertEqual(empty_row["Hospital Name"], "")
        self.assertEqual(empty_row["Total Bill Amount (INR)"], "800.00")

        # PDF export verification
        pdf_res = self.client.get("/api/reports/export/pdf")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers["content-type"], "application/pdf")
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))

        doc = pymupdf.open(stream=pdf_res.content, filetype="pdf")
        try:
            text = "\n".join(p.get_text("text") for p in doc)
            self.assertIn("HOSPITAL BILL AUDIT REPORT", text)
            self.assertIn("MediAudit AI", text)
            self.assertIn("Sunrise Medical", text)
            self.assertIn("₹12,800.00", text)
            self.assertIn("₹5,500.00", text)
            self.assertIn(f"Page 1 of {len(doc)}", text)
        finally:
            doc.close()

    def test_utc_midnight_crossing_date_filter_and_summary_consistency(self) -> None:
        """Ensure UTC timestamps near midnight align consistently with local calendar date filters and summaries."""
        sample = self._run_sample_audit(hospital_name="Midnight Timezone Clinic", bill_number="MTC-01")
        audit_id = sample["audit_id"]

        # Simulate a record stored at 2026-12-02 21:45:00 UTC (2026-12-03 03:15:00 +05:30 IST)
        utc_ts = datetime(2026, 12, 2, 21, 45, 0, tzinfo=timezone.utc)
        ist_tz = timezone(timedelta(hours=5, minutes=30))
        expected_local_day = utc_ts.astimezone(ist_tz).date()

        with patch("app.services.history_service._to_local_date", return_value=expected_local_day):
            hit = self.client.get(
                "/api/history",
                params={"start_date": "2026-12-03", "end_date": "2026-12-03"},
            )
            self.assertEqual(hit.status_code, 200)
            self.assertEqual(hit.json()["total_count"], 1)
            self.assertEqual(hit.json()["records"][0]["audit_id"], audit_id)

            summary = self.client.get(
                "/api/history/summary",
                params={"start_date": "2026-12-03", "end_date": "2026-12-03"},
            )
            self.assertEqual(summary.status_code, 200)
            self.assertEqual(summary.json()["daily_activity"][0]["date"], "2026-12-03")

            miss = self.client.get(
                "/api/history",
                params={"start_date": "2026-12-02", "end_date": "2026-12-02"},
            )
            self.assertEqual(miss.status_code, 200)
            self.assertEqual(miss.json()["total_count"], 0)

        # Invalid date format returns clear HTTP 400
        bad_date = self.client.get("/api/history", params={"start_date": "invalid-date"})
        self.assertEqual(bad_date.status_code, 400)


if __name__ == "__main__":
    unittest.main()
