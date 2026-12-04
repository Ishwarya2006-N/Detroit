"""Comprehensive tests for Innovation 2: Agentic AI Pre-Bill Guardian."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, inspect, select, text

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

from app.database import get_session_factory, init_db
from app.main import app
from app.models.audit import AuditedBill
from app.models.dispute import DisputeLetter
from app.models.evidence import (
    AuditedBillLineItem,
    ClinicalEvidenceDocument,
    EvidenceGraphEdge,
    EvidenceGraphNode,
    EvidenceVerificationResult,
)
from app.models.guardian import GuardianAgentResult, GuardianReview, GuardianSession
from app.models.insurance import InsuranceEvaluation
from app.services.history_service import clear_audit_history

_BACKEND_DIR = Path(__file__).resolve().parent.parent


class PreBillGuardianTests(unittest.TestCase):
    """Test suite for the 5-agent Pre-Bill Guardian orchestrator, routes, privacy, and DB persistence."""

    @classmethod
    def setUpClass(cls) -> None:
        init_db(force_create_all=True)
        cls.client = TestClient(app)

    def _clear_all_tables(self) -> None:
        session = get_session_factory()()
        try:
            session.execute(delete(GuardianReview))
            session.execute(delete(GuardianAgentResult))
            session.execute(delete(GuardianSession))
            session.execute(delete(DisputeLetter))
            session.execute(delete(InsuranceEvaluation))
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
        self._clear_all_tables()

    def tearDown(self) -> None:
        self._clear_all_tables()

    def test_full_5_agent_orchestration_endpoints_financial_separation_and_hitl_gate(self) -> None:
        # 1. Run audit first and confirm 1 finding (₹600 duplicate CBC)
        bill_header = {
            "hospital_name": "Synthetic Guardian Medical Center",
            "bill_number": "SGM-2026-901",
            "bill_date": "2026-12-01",
            "total_amount": 14200.0,
        }
        line_items = [
            {
                "item_id": "g1",
                "service_name": "Complete Blood Count (CBC)",
                "quantity": 1,
                "unit_price": 600.0,
                "total_amount": 600.0,
            },
            {
                "item_id": "g2",
                "service_name": "Complete Blood Count (CBC)",
                "quantity": 1,
                "unit_price": 600.0,
                "total_amount": 600.0,
            },
            {
                "item_id": "g3",
                "service_name": "Paracetamol 500mg, quantity 10 tablets",
                "quantity": 10,
                "unit_price": 10.0,
                "total_amount": 100.0,
            },
            {
                "item_id": "g4",
                "service_name": "MRI Brain Scan",
                "quantity": 1,
                "unit_price": 12000.0,
                "total_amount": 12000.0,
            },
            {
                "item_id": "g5",
                "service_name": "Surgical Consumables Pack",
                "quantity": 1,
                "unit_price": 900.0,
                "total_amount": 900.0,
            },
        ]
        audit_res = self.client.post("/api/audit/run", json={"header": bill_header, "line_items": line_items})
        self.assertEqual(audit_res.status_code, 200)
        audit_data = audit_res.json()
        audit_id = audit_data["audit_id"]

        dup_finding = next(f for f in audit_data["findings"] if f["issue_category"] == "duplicate_charge")
        review_updates = [
            {
                "finding_id": f["finding_id"],
                "potential_disputed_amount": f["potential_disputed_amount"],
                "reviewer_status": "confirmed" if f["finding_id"] == dup_finding["finding_id"] else "needs_review",
            }
            for f in audit_data["findings"]
        ]
        rev_res = self.client.post(
            "/api/audit/review-summary",
            json={"audit_id": audit_id, "findings": review_updates},
        )
        self.assertEqual(rev_res.status_code, 200)

        # 2. Upload Prescription showing Paracetamol qty 5 vs billed qty 10, plus CBC qty 2 match
        rx_res = self.client.post(
            "/api/evidence/upload",
            data={
                "document_type": "doctor_prescription",
                "bill_id": audit_id,
                "manual_text": (
                    "Complete Blood Count (CBC) Qty: 2\n"
                    "Paracetamol 500mg, quantity 5 tablets"
                ),
            },
        )
        self.assertEqual(rx_res.status_code, 200)

        # 3. Start Pre-Bill Guardian via POST /api/guardian/start
        start_payload = {
            "audit_id": audit_id,
            "bill_id": audit_id,
            "policy": {
                "provider_name": "Star Health Insurance (Illustrative Sample)",
                "policy_number": "SYNTH-POL-SECRET-777",
                "policy_type": "Family Floater",
                "sum_insured": 500000.0,
                "policy_start_date": "2026-01-01",
                "policy_expiry_date": "2026-12-31",
                "network_status": "in_network",
                "copay_percentage": 10.0,
                "deductible_amount": 0.0,
            },
            "generate_dispute_draft": True,
        }
        g_res = self.client.post("/api/guardian/start", json=start_payload)
        self.assertEqual(g_res.status_code, 200)
        g_data = g_res.json()
        session_id = g_data["session_id"]

        self.assertTrue(session_id.startswith("GRD-"))
        self.assertEqual(g_data["orchestrator_engine"], "deterministic_state_graph")
        self.assertEqual(g_data["session_status"], "awaiting_human_review")
        self.assertTrue(g_data["human_approval_required"])
        self.assertFalse(g_data["human_approved"])
        self.assertEqual(g_data["linked_audit_id"], audit_id)
        self.assertIsNotNone(g_data["linked_evaluation_id"])
        self.assertIsNotNone(g_data["linked_dispute_id"])

        # Reusing audit_id must NOT create duplicate AuditedBill rows
        session = get_session_factory()()
        try:
            bill_count = session.scalar(select(func.count()).select_from(AuditedBill))
            self.assertEqual(bill_count, 1)
        finally:
            session.close()

        # Verify exact 5 specialist agents via GET /api/guardian/agent-results/{session_id}
        agents_res = self.client.get(f"/api/guardian/agent-results/{session_id}")
        self.assertEqual(agents_res.status_code, 200)
        agents_data = agents_res.json()
        self.assertEqual(agents_data["total_agents"], 5)
        self.assertEqual(
            [a["agent_key"] for a in agents_data["agent_results"]],
            [
                "clinical_evidence",
                "billing_validation",
                "insurance_analysis",
                "financial_impact",
                "documentation",
            ],
        )

        # Verify Financial Impact Agent strictly separates buckets & avoids double-counting
        fin = g_data["financial_impact"]
        self.assertTrue(fin["double_counting_prevented"])
        self.assertEqual(fin["total_billed_amount"], 14200.0)
        self.assertEqual(fin["confirmed_financial_amounts"], 600.0)
        self.assertGreater(fin["potential_financial_impact"], 0.0)
        self.assertGreater(fin["unverified_amounts"], 0.0)
        reconciled = round(
            fin["confirmed_financial_amounts"]
            + fin["potential_financial_impact"]
            + fin["unverified_amounts"]
            + fin["verified_baseline_amount"],
            2,
        )
        self.assertEqual(reconciled, fin["total_billed_amount"])

        # Draft dispute packet MUST stay strictly "Draft" (never auto-approved)
        dispute_res = self.client.get(f"/api/disputes/{g_data['linked_dispute_id']}")
        self.assertEqual(dispute_res.status_code, 200)
        self.assertEqual(dispute_res.json()["status"], "Draft")

        # Verify privacy protection in persisted DB rows & GET /api/guardian/{session_id}
        get_res = self.client.get(f"/api/guardian/{session_id}")
        self.assertEqual(get_res.status_code, 200)
        self.assertNotIn("SYNTH-POL-SECRET-777", str(get_res.json()))
        self.assertNotIn("SYNTH-POL-SECRET-777", str(agents_data))

        # 4. Submit mandatory human review decision via POST /api/guardian/review (with PII note scrubbed)
        review_res = self.client.post(
            "/api/guardian/review",
            json={
                "session_id": session_id,
                "decision": "approved_for_dispute_prep",
                "reviewer_role": "Senior Auditor",
                "reviewer_note": "Confirmed duplicate CBC and Paracetamol variance; contact 9876543210 omitted.",
                "approved_action_ids": [a["action_id"] for a in g_data["action_checklist"][:2]],
            },
        )
        self.assertEqual(review_res.status_code, 200)
        reviewed = review_res.json()
        self.assertEqual(reviewed["session_status"], "approved_for_dispute_prep")
        self.assertTrue(reviewed["human_approved"])
        self.assertEqual(len(reviewed["reviews"]), 1)
        self.assertNotIn("9876543210", reviewed["reviews"][0]["reviewer_note"])

        # Dispute letter remains Draft until explicitly approved separately
        dispute_after = self.client.get(f"/api/disputes/{g_data['linked_dispute_id']}").json()
        self.assertEqual(dispute_after["status"], "Draft")

    def test_guardian_session_restoration_and_review_persistence_across_reload(self) -> None:
        # Start Guardian session on synthetic bill
        start_res = self.client.post(
            "/api/guardian/start",
            json={
                "header": {
                    "hospital_name": "Continuity Verification Hospital",
                    "bill_number": "CVH-2026-11",
                    "bill_date": "2026-12-03",
                    "total_amount": 1800.0,
                },
                "line_items": [
                    {
                        "item_id": "c1",
                        "service_name": "Complete Blood Count (CBC)",
                        "quantity": 1,
                        "unit_price": 600.0,
                        "total_amount": 600.0,
                    },
                    {
                        "item_id": "c2",
                        "service_name": "Surgical Consumables Pack",
                        "quantity": 1,
                        "unit_price": 1200.0,
                        "total_amount": 1200.0,
                    },
                ],
                "generate_dispute_draft": False,
            },
        )
        self.assertEqual(start_res.status_code, 200)
        started = start_res.json()
        session_id = started["session_id"]

        # Submit one explicit "request_more_evidence" human review action
        note_text = "Request supporting clinical sheet for Surgical Consumables Pack."
        rev_res = self.client.post(
            "/api/guardian/review",
            json={
                "session_id": session_id,
                "decision": "request_more_evidence",
                "reviewer_role": "Billing Reviewer",
                "reviewer_note": note_text,
                "approved_action_ids": [a["action_id"] for a in started["action_checklist"]],
            },
        )
        self.assertEqual(rev_res.status_code, 200)

        # Simulate browser refresh reloading via GET /api/guardian/{session_id} and /agent-results/{session_id}
        reloaded = self.client.get(f"/api/guardian/{session_id}")
        self.assertEqual(reloaded.status_code, 200)
        reloaded_data = reloaded.json()
        self.assertEqual(reloaded_data["session_status"], "more_evidence_requested")
        self.assertFalse(reloaded_data["human_approved"])
        self.assertEqual(len(reloaded_data["reviews"]), 1)
        self.assertEqual(reloaded_data["reviews"][0]["decision"], "request_more_evidence")
        self.assertEqual(reloaded_data["reviews"][0]["reviewer_note"], note_text)
        self.assertEqual(reloaded_data["financial_impact"], started["financial_impact"])
        self.assertEqual(len(reloaded_data["action_checklist"]), len(started["action_checklist"]))

        agents_reloaded = self.client.get(f"/api/guardian/agent-results/{session_id}")
        self.assertEqual(agents_reloaded.status_code, 200)
        self.assertEqual(agents_reloaded.json()["total_agents"], 5)

        # Confirm directly in DB that exactly 1 GuardianSession and 1 GuardianReview row were created (no duplicates)
        db_sess = get_session_factory()()
        try:
            sess_count = db_sess.scalar(
                select(func.count()).select_from(GuardianSession).where(GuardianSession.session_id == session_id)
            )
            rev_count = db_sess.scalar(
                select(func.count()).select_from(GuardianReview).where(GuardianReview.session_id == session_id)
            )
            self.assertEqual(sess_count, 1)
            self.assertEqual(rev_count, 1)
        finally:
            db_sess.close()

    def test_guardian_graceful_execution_without_clinical_docs_or_insurance_policy(self) -> None:
        start_res = self.client.post(
            "/api/guardian/start",
            json={
                "header": {
                    "hospital_name": "Standalone Test Clinic",
                    "bill_number": "STC-55",
                    "bill_date": "2026-12-01",
                    "total_amount": 800.0,
                },
                "line_items": [
                    {
                        "item_id": "s1",
                        "service_name": "General Medicine Consultation",
                        "quantity": 1,
                        "unit_price": 800.0,
                        "total_amount": 800.0,
                    }
                ],
                "generate_dispute_draft": False,
            },
        )
        self.assertEqual(start_res.status_code, 200)
        body = start_res.json()
        by_key = {a["agent_key"]: a for a in body["agent_results"]}
        self.assertEqual(by_key["clinical_evidence"]["status"], "warning")
        self.assertIn("never proves", by_key["clinical_evidence"]["summary"].lower())
        self.assertEqual(by_key["insurance_analysis"]["status"], "skipped")
        self.assertIsNone(body["linked_dispute_id"])
        self.assertFalse(body["human_approved"])

    def test_guardian_error_handling_and_validation(self) -> None:
        self.assertEqual(self.client.get("/api/guardian/GRD-NOTFOUND").status_code, 404)
        self.assertEqual(self.client.get("/api/guardian/agent-results/GRD-NOTFOUND").status_code, 404)
        self.assertEqual(self.client.post("/api/guardian/start", json={"bill_id": "MISSING"}).status_code, 400)
        self.assertEqual(
            self.client.post(
                "/api/guardian/review",
                json={"session_id": "GRD-1", "decision": "auto_reject_claim"},
            ).status_code,
            422,
        )

    def test_alembic_0004_migration_is_strictly_additive_and_preserves_existing_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_db = Path(tmp_dir) / "migration_0004_safety.db"
            sqlite_url = f"sqlite+pysqlite:///{tmp_db.as_posix()}"

            alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
            alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
            alembic_cfg.set_main_option("sqlalchemy.url", sqlite_url)

            command.upgrade(alembic_cfg, "0003_evidence_safe_page_preview")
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
                            "VALUES ('AUD-PRE0004', 'Legacy Preservation Clinic', 'LPC-01', '2026-12-01', 'INR', 1000.0, "
                            "1, 0, 0, 0, 0, 0.0, 0.0, 'Completed', '{}', '{}', '2026-12-01 10:00:00', '2026-12-01 10:00:00')"
                        )
                    )
            finally:
                eng1.dispose()

            command.upgrade(alembic_cfg, "head")
            eng2 = create_engine(sqlite_url)
            try:
                tables = set(inspect(eng2).get_table_names())
                self.assertTrue(
                    {"guardian_sessions", "guardian_agent_results", "guardian_reviews"}.issubset(tables)
                )
                with eng2.connect() as conn:
                    row = conn.execute(
                        text("SELECT audit_id FROM audited_bills WHERE audit_id = 'AUD-PRE0004'")
                    ).fetchone()
                    self.assertIsNotNone(row)
            finally:
                eng2.dispose()

            command.downgrade(alembic_cfg, "0003_evidence_safe_page_preview")
            eng3 = create_engine(sqlite_url)
            try:
                tables_after = set(inspect(eng3).get_table_names())
                self.assertNotIn("guardian_sessions", tables_after)
                self.assertIn("clinical_evidence_documents", tables_after)
                with eng3.connect() as conn:
                    row = conn.execute(
                        text("SELECT audit_id FROM audited_bills WHERE audit_id = 'AUD-PRE0004'")
                    ).fetchone()
                    self.assertIsNotNone(row)
            finally:
                eng3.dispose()

            command.upgrade(alembic_cfg, "head")


if __name__ == "__main__":
    unittest.main()
