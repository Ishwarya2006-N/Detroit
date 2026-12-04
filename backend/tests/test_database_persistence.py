"""Task 8 tests: SQLAlchemy 2.0 ORM persistence, Alembic migrations, privacy, and end-to-end DB repositories."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, inspect, select

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

from app.database import get_session_factory, init_db, normalize_database_url
from app.main import app
from app.models.audit import AuditedBill, AuditFinding, ReviewerDecision
from app.models.dispute import DisputeLetter
from app.models.insurance import InsuranceEvaluation
from app.services.history_service import clear_audit_history

_BACKEND_DIR = Path(__file__).resolve().parent.parent


class DatabasePersistenceTests(unittest.TestCase):
    """Verify PostgreSQL-compatible ORM schema, Alembic migrations, and API persistence."""

    @classmethod
    def setUpClass(cls) -> None:
        init_db(force_create_all=True)
        cls.client = TestClient(app)

    def _clear_all_tables(self) -> None:
        session = get_session_factory()()
        try:
            session.execute(delete(DisputeLetter))
            session.execute(delete(InsuranceEvaluation))
            session.commit()
        finally:
            session.close()
        clear_audit_history()

    def setUp(self) -> None:
        self._clear_all_tables()

    def tearDown(self) -> None:
        self._clear_all_tables()

    def test_url_normalization_supports_postgresql_psycopg(self) -> None:
        self.assertEqual(
            normalize_database_url("postgresql://user:pass@localhost:5432/db"),
            "postgresql+psycopg://user:pass@localhost:5432/db",
        )
        self.assertEqual(
            normalize_database_url("postgres://user:pass@localhost:5432/db"),
            "postgresql+psycopg://user:pass@localhost:5432/db",
        )
        self.assertEqual(
            normalize_database_url("sqlite+pysqlite:///:memory:"),
            "sqlite+pysqlite:///:memory:",
        )

    def test_health_endpoint_reports_database_metadata(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["database_status"], "connected")
        self.assertEqual(body["database_dialect"], "sqlite")
        self.assertIn(body["storage_mode"], {"sqlite_fallback", "sqlite"})

    def test_alembic_upgrade_and_downgrade_migrations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_db = Path(tmp_dir) / "alembic_verify.db"
            sqlite_url = f"sqlite+pysqlite:///{tmp_db.as_posix()}"

            alembic_cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
            alembic_cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
            alembic_cfg.set_main_option("sqlalchemy.url", sqlite_url)

            command.upgrade(alembic_cfg, "head")

            engine = create_engine(sqlite_url)
            try:
                inspector = inspect(engine)
                tables = set(inspector.get_table_names())
                self.assertTrue(
                    {
                        "audited_bills",
                        "audit_findings",
                        "reviewer_decisions",
                        "insurance_evaluations",
                        "dispute_letters",
                    }.issubset(tables)
                )
            finally:
                engine.dispose()

            command.downgrade(alembic_cfg, "base")

            engine_after = create_engine(sqlite_url)
            try:
                inspector_after = inspect(engine_after)
                remaining_tables = set(inspector_after.get_table_names())
                for app_table in (
                    "audited_bills",
                    "audit_findings",
                    "reviewer_decisions",
                    "insurance_evaluations",
                    "dispute_letters",
                ):
                    self.assertNotIn(app_table, remaining_tables)
            finally:
                engine_after.dispose()

            command.upgrade(alembic_cfg, "head")

    def test_end_to_end_persistence_links_audit_findings_decisions_insurance_and_dispute(self) -> None:
        audit_payload = {
            "header": {
                "hospital_name": "Sunrise Test Hospital",
                "bill_number": "STH-9001",
                "bill_date": "2026-11-15",
                "total_amount": 3200.0,
            },
            "line_items": [
                {
                    "item_id": "item-1",
                    "service_name": "Complete Blood Count (CBC)",
                    "quantity": 1,
                    "unit_price": 600.0,
                    "total_amount": 600.0,
                },
                {
                    "item_id": "item-2",
                    "service_name": "Complete Blood Count (CBC)",
                    "quantity": 1,
                    "unit_price": 600.0,
                    "total_amount": 600.0,
                },
                {
                    "item_id": "item-3",
                    "service_name": "General Ward Room Charge",
                    "quantity": 1,
                    "unit_price": 2000.0,
                    "total_amount": 2000.0,
                },
            ],
        }
        audit_res = self.client.post("/api/audit/run", json=audit_payload)
        self.assertEqual(audit_res.status_code, 200)
        audit_data = audit_res.json()
        audit_id = audit_data["audit_id"]
        self.assertGreater(len(audit_data["findings"]), 0)

        first_finding = audit_data["findings"][0]
        updated_findings = []
        for idx, finding in enumerate(audit_data["findings"]):
            copy_f = dict(finding)
            copy_f["reviewer_status"] = "confirmed" if idx == 0 else "dismissed"
            updated_findings.append(copy_f)

        review_res = self.client.post(
            "/api/audit/review-summary",
            json={"audit_id": audit_id, "findings": updated_findings},
        )
        self.assertEqual(review_res.status_code, 200)

        insurance_payload = {
            "audit_id": audit_id,
            "policy": {
                "provider_name": "Star Health Allied Insurance",
                "policy_number": "SYNTH-SECRET-POL-998877",
                "policy_type": "Family Floater",
                "sum_insured": 500000.0,
                "start_date": "2026-01-01",
                "expiry_date": "2026-12-31",
                "network_status": "in_network",
                "co_payment_percentage": 10.0,
                "deductible_amount": 0.0,
            },
            "header": audit_payload["header"],
            "line_items": audit_payload["line_items"],
        }
        ins_res = self.client.post("/api/insurance/check", json=insurance_payload)
        self.assertEqual(ins_res.status_code, 200)
        ins_data = ins_res.json()
        self.assertTrue(ins_data["evaluation_id"].startswith("INS-"))

        dispute_payload = {
            "audit_id": audit_id,
            "header": audit_payload["header"],
            "patient": {"patient_name": "Synthetic Patient"},
            "audit_findings": updated_findings,
            "insurance_summary": ins_data["summary"],
        }
        disp_res = self.client.post("/api/disputes/generate", json=dispute_payload)
        self.assertEqual(disp_res.status_code, 200)
        dispute_id = disp_res.json()["dispute_id"]

        approve_res = self.client.post(
            f"/api/disputes/{dispute_id}/approve",
            json={"approved_by": "Billing Reviewer"},
        )
        self.assertEqual(approve_res.status_code, 200)
        self.assertEqual(approve_res.json()["status"], "Approved")

        # Verify directly via a brand-new SQLAlchemy session across all 5 tables.
        session = get_session_factory()()
        try:
            bill_row = session.scalar(select(AuditedBill).where(AuditedBill.audit_id == audit_id))
            self.assertIsNotNone(bill_row)
            assert bill_row is not None
            self.assertEqual(bill_row.confirmed_findings_count, 1)
            self.assertEqual(bill_row.dismissed_findings_count, len(updated_findings) - 1)

            finding_rows = session.scalars(
                select(AuditFinding).where(AuditFinding.audited_bill_id == bill_row.id)
            ).all()
            self.assertEqual(len(finding_rows), len(updated_findings))

            decision_row = session.scalar(
                select(ReviewerDecision)
                .join(AuditFinding, ReviewerDecision.audit_finding_id == AuditFinding.id)
                .where(
                    AuditFinding.audited_bill_id == bill_row.id,
                    AuditFinding.finding_id == first_finding["finding_id"],
                )
            )
            self.assertIsNotNone(decision_row)
            assert decision_row is not None
            self.assertEqual(decision_row.decision_status, "confirmed")

            eval_row = session.scalar(
                select(InsuranceEvaluation).where(InsuranceEvaluation.evaluation_id == ins_data["evaluation_id"])
            )
            self.assertIsNotNone(eval_row)
            assert eval_row is not None
            self.assertEqual(eval_row.audited_bill_id, bill_row.id)
            self.assertEqual(eval_row.provider_name, "Star Health Allied Insurance")
            # Privacy check: raw policy number is never stored on InsuranceEvaluation.
            self.assertFalse(hasattr(eval_row, "policy_number"))

            dispute_row = session.scalar(
                select(DisputeLetter).where(DisputeLetter.dispute_id == dispute_id)
            )
            self.assertIsNotNone(dispute_row)
            assert dispute_row is not None
            self.assertEqual(dispute_row.audited_bill_id, bill_row.id)
            self.assertEqual(dispute_row.status, "Approved")
            self.assertEqual(dispute_row.approved_by, "Billing Reviewer")
        finally:
            session.close()

        # Verify History and Reports endpoints read linked records back from DB.
        detail_res = self.client.get(f"/api/history/{audit_id}")
        self.assertEqual(detail_res.status_code, 200)
        detail = detail_res.json()
        self.assertEqual(detail["dispute_status"], "Approved")
        self.assertEqual(detail["dispute_id"], dispute_id)

        pdf_res = self.client.get("/api/reports/export/pdf")
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers["content-type"], "application/pdf")

        csv_res = self.client.get("/api/reports/export/csv")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("STH-9001", csv_res.text)

    def test_deleting_audited_bill_cascades_findings_and_decisions_and_preserves_dispute(self) -> None:
        audit_res = self.client.post(
            "/api/audit/run",
            json={
                "header": {"hospital_name": "Cascade Clinic", "bill_number": "CC-1", "total_amount": 1200.0},
                "line_items": [
                    {"item_id": "1", "service_name": "CBC Test", "quantity": 1, "unit_price": 600.0, "total_amount": 600.0},
                    {"item_id": "2", "service_name": "CBC Test", "quantity": 1, "unit_price": 600.0, "total_amount": 600.0},
                ],
            },
        )
        self.assertEqual(audit_res.status_code, 200)
        audit_id = audit_res.json()["audit_id"]

        disp_res = self.client.post(
            "/api/disputes/generate",
            json={
                "audit_id": audit_id,
                "header": {"hospital_name": "Cascade Clinic", "bill_number": "CC-1", "total_amount": 1200.0},
                "audit_findings": audit_res.json()["findings"],
            },
        )
        self.assertEqual(disp_res.status_code, 200)
        dispute_id = disp_res.json()["dispute_id"]

        session = get_session_factory()()
        try:
            bill = session.scalar(select(AuditedBill).where(AuditedBill.audit_id == audit_id))
            self.assertIsNotNone(bill)
            session.delete(bill)
            session.commit()

            remaining_findings = session.scalars(select(AuditFinding)).all()
            remaining_decisions = session.scalars(select(ReviewerDecision)).all()
            self.assertEqual(len(remaining_findings), 0)
            self.assertEqual(len(remaining_decisions), 0)

            preserved_dispute = session.scalar(select(DisputeLetter).where(DisputeLetter.dispute_id == dispute_id))
            self.assertIsNotNone(preserved_dispute)
            assert preserved_dispute is not None
            self.assertIsNone(preserved_dispute.audited_bill_id)
        finally:
            session.close()


if __name__ == "__main__":
    unittest.main()
