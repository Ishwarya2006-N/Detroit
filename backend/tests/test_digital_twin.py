"""Comprehensive tests for Innovation 3: Patient Financial Digital Twin."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, inspect, select

try:
    from tests import db_test_setup as _db_test_setup  # noqa: F401
except ImportError:
    import db_test_setup as _db_test_setup  # noqa: F401

from app.database import get_session_factory, init_db
from app.main import app
from app.models.audit import AuditedBill
from app.models.digital_twin import (
    DigitalTwinProfile,
    DigitalTwinRecordLink,
    DigitalTwinScenario,
)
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


class DigitalTwinTests(unittest.TestCase):
    """Test suite for Patient Financial Digital Twin guardrails, math, and routes."""

    @classmethod
    def setUpClass(cls) -> None:
        init_db(force_create_all=True)
        cls.client = TestClient(app)

    def _clear_all_tables(self) -> None:
        session = get_session_factory()()
        try:
            session.execute(delete(DigitalTwinScenario))
            session.execute(delete(DigitalTwinRecordLink))
            session.execute(delete(DigitalTwinProfile))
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

    def _seed_synthetic_bill_and_eval(
        self,
        *,
        audit_id: str,
        bill_date: str | None,
        total_bill: float,
        eval_id: str | None = None,
        covered: float = 0.0,
        non_covered: float = 0.0,
        patient_payable: float = 0.0,
        deductible_applied: float = 0.0,
        copay_applied: float = 0.0,
        hospital_name: str = "Synthetic Mercy Hospital",
    ) -> tuple[AuditedBill, InsuranceEvaluation | None]:
        session = get_session_factory()()
        try:
            bill = AuditedBill(
                audit_id=audit_id,
                hospital_name=hospital_name,
                bill_number=f"BN-{audit_id}",
                bill_date=bill_date,
                currency="INR",
                total_bill_amount=total_bill,
                audited_line_items_count=2,
                flagged_findings_count=1,
                confirmed_findings_count=0,
                needs_review_findings_count=1,
                dismissed_findings_count=0,
                potential_disputed_amount=1000.0,
                confirmed_disputed_amount=0.0,
                audit_status="Review Needed",
                category_counts={"duplicate_charge": 1},
                severity_counts={"medium": 1},
            )
            session.add(bill)
            session.flush()
            ev_obj = None
            if eval_id:
                ev_obj = InsuranceEvaluation(
                    evaluation_id=eval_id,
                    audited_bill_id=bill.id,
                    provider_name="Synthetic Health Shield",
                    policy_type="Comprehensive Floater",
                    network_status="in_network",
                    policy_complete=True,
                    coverage_status="covered_with_deductions",
                    currency="INR",
                    total_hospital_bill=total_bill,
                    estimated_covered_amount=covered,
                    estimated_non_covered_amount=non_covered,
                    patient_payable_amount=patient_payable,
                    remaining_insurance_balance=None,
                    deductible_applied=deductible_applied,
                    copay_applied=copay_applied,
                    sum_insured_shortfall=0.0,
                )
                session.add(ev_obj)
            session.commit()
            session.refresh(bill)
            if ev_obj:
                session.refresh(ev_obj)
            return bill, ev_obj
        finally:
            session.close()

    def test_explicit_authorization_required_and_zero_auto_linking(self) -> None:
        self._seed_synthetic_bill_and_eval(
            audit_id="AUD-SYN-AUTH1",
            bill_date="2026-05-10",
            total_bill=25000.0,
            hospital_name="Same Hospital Name Clinic",
        )
        self._seed_synthetic_bill_and_eval(
            audit_id="AUD-SYN-AUTH2",
            bill_date="2026-05-11",
            total_bill=18000.0,
            hospital_name="Same Hospital Name Clinic",
        )

        # Attempting to link without authorization_confirmed=true must fail cleanly
        denied = self.client.post(
            "/api/digital-twin/create",
            json={
                "patient_id": "PTW-AUTH-TEST",
                "authorization_confirmed": False,
                "audit_ids": ["AUD-SYN-AUTH1"],
            },
        )
        self.assertEqual(denied.status_code, 422)

        # Unlinked shell creation with 0 links must report zero spend (never auto-link by hospital name)
        shell = self.client.post(
            "/api/digital-twin/create",
            json={
                "authorization_confirmed": False,
                "profile_label": "Empty Synthetic Shell",
            },
        )
        self.assertEqual(shell.status_code, 200, shell.text)
        shell_body = shell.json()
        self.assertTrue(shell_body["patient_id"].startswith("PTW-"))
        self.assertEqual(shell_body["actual_verified_financials"]["linked_bills_count"], 0)
        self.assertEqual(shell_body["actual_verified_financials"]["total_billed_all_linked"], 0.0)

        # Linking ONLY AUD-SYN-AUTH1 must NOT auto-include AUD-SYN-AUTH2 even with identical hospital_name
        authorized = self.client.post(
            "/api/digital-twin/create",
            json={
                "patient_id": shell_body["patient_id"],
                "authorization_confirmed": True,
                "authorization_reference": "CONSENT-SYN-001",
                "audit_ids": ["AUD-SYN-AUTH1"],
            },
        )
        self.assertEqual(authorized.status_code, 200, authorized.text)
        body = authorized.json()
        self.assertEqual(body["actual_verified_financials"]["linked_bills_count"], 1)
        self.assertEqual(body["actual_verified_financials"]["total_billed_all_linked"], 25000.0)

    def test_pii_and_raw_policy_number_rejected(self) -> None:
        for bad_payload in [
            {"patient_id": "patient@example.com", "authorization_confirmed": True},
            {"patient_id": "PTW-PII-1", "patient_name": "John Doe"},
            {"patient_id": "PTW-PII-2", "policy_number": "POL-99887766"},
            {
                "patient_id": "PTW-PII-3",
                "policy_conditions": {"nested": {"aadhaar": "123412341234"}},
            },
        ]:
            resp = self.client.post("/api/digital-twin/create", json=bad_payload)
            self.assertEqual(resp.status_code, 422, f"Expected 422 for {bad_payload}")

    def test_duplicate_bill_links_and_duplicate_evaluations_prevented(self) -> None:
        bill, _ = self._seed_synthetic_bill_and_eval(
            audit_id="AUD-DUP-1",
            bill_date="2026-06-15",
            total_bill=30000.0,
            eval_id="EVAL-DUP-A",
            covered=22000.0,
            non_covered=2000.0,
            patient_payable=6000.0,
            deductible_applied=2000.0,
            copay_applied=4000.0,
        )
        # Seed a SECOND InsuranceEvaluation pointing to the exact SAME underlying AuditedBill
        session = get_session_factory()()
        try:
            session.add(
                InsuranceEvaluation(
                    evaluation_id="EVAL-DUP-B",
                    audited_bill_id=bill.id,
                    provider_name="Synthetic Health Shield",
                    policy_type="Comprehensive Floater",
                    network_status="in_network",
                    policy_complete=True,
                    coverage_status="covered_with_deductions",
                    currency="INR",
                    total_hospital_bill=30000.0,
                    estimated_covered_amount=22000.0,
                    estimated_non_covered_amount=2000.0,
                    patient_payable_amount=6000.0,
                    deductible_applied=2000.0,
                    copay_applied=4000.0,
                    sum_insured_shortfall=0.0,
                )
            )
            session.commit()
        finally:
            session.close()

        resp = self.client.post(
            "/api/digital-twin/create",
            json={
                "patient_id": "PTW-DEDUP-1",
                "annual_sum_insured": 100000.0,
                "annual_deductible": 5000.0,
                "copay_percentage": 10.0,
                "policy_year_start": "2026-04-01",
                "policy_year_end": "2027-03-31",
                "authorization_confirmed": True,
                "audit_ids": ["AUD-DUP-1", "AUD-DUP-1"],
                "evaluation_ids": ["EVAL-DUP-A", "EVAL-DUP-A", "EVAL-DUP-B"],
            },
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()

        # Must count AUD-DUP-1 ONCE and EVAL-DUP-A ONCE (EVAL-DUP-B skipped as same-bill duplicate)
        self.assertEqual(body["actual_verified_financials"]["linked_bills_count"], 1)
        self.assertEqual(body["actual_verified_financials"]["total_billed_all_linked"], 30000.0)
        self.assertEqual(body["insurance_estimates"]["linked_evaluations_count"], 1)
        self.assertEqual(body["insurance_estimates"]["utilised_sum_insured"], 22000.0)
        self.assertEqual(body["insurance_estimates"]["remaining_sum_insured"], 78000.0)
        self.assertIn("audited_bill:AUD-DUP-1", body["linking_report"]["duplicate_links_skipped"])
        self.assertIn("EVAL-DUP-B", body["linking_report"]["duplicate_bill_evaluations_skipped"])

    def test_policy_year_boundaries_and_missing_policy_fields_no_invented_defaults(self) -> None:
        # Bill 1: Previous policy year (2025-11-10)
        self._seed_synthetic_bill_and_eval(
            audit_id="AUD-PY-OLD",
            bill_date="2025-11-10",
            total_bill=40000.0,
            eval_id="EVAL-PY-OLD",
            covered=32000.0,
            non_covered=3000.0,
            patient_payable=5000.0,
            deductible_applied=5000.0,
            copay_applied=0.0,
        )
        # Bill 2: Active policy year (2026-07-15)
        self._seed_synthetic_bill_and_eval(
            audit_id="AUD-PY-CUR",
            bill_date="2026-07-15",
            total_bill=50000.0,
            eval_id="EVAL-PY-CUR",
            covered=40500.0,
            non_covered=2000.0,
            patient_payable=7500.0,
            deductible_applied=3000.0,
            copay_applied=4500.0,
        )

        # Profile with active policy year 2026-04-01 to 2027-03-31
        created = self.client.post(
            "/api/digital-twin/create",
            json={
                "patient_id": "PTW-POL-YEAR",
                "provider_name": "Synthetic Care Insurer",
                "policy_type": "Family Floater",
                "network_status": "in_network",
                "policy_year_label": "FY 2026-27",
                "policy_year_start": "2026-04-01",
                "policy_year_end": "2027-03-31",
                "annual_sum_insured": 200000.0,
                "annual_deductible": 10000.0,
                "copay_percentage": 10.0,
                "authorization_confirmed": True,
                "audit_ids": ["AUD-PY-OLD", "AUD-PY-CUR"],
                "evaluation_ids": ["EVAL-PY-OLD", "EVAL-PY-CUR"],
            },
        )
        self.assertEqual(created.status_code, 200, created.text)
        body = created.json()

        actual = body["actual_verified_financials"]
        est = body["insurance_estimates"]

        self.assertEqual(actual["linked_bills_count"], 2)
        self.assertEqual(actual["active_policy_year_bills_count"], 1)
        self.assertEqual(actual["outside_policy_year_bills_count"], 1)
        self.assertEqual(actual["total_billed_all_linked"], 90000.0)
        self.assertEqual(actual["total_billed_active_policy_year"], 50000.0)

        # Only EVAL-PY-CUR counts toward active policy-year utilisation and deductible!
        self.assertEqual(est["utilised_sum_insured"], 40500.0)
        self.assertEqual(est["remaining_sum_insured"], 159500.0)
        self.assertEqual(est["deductible_absorbed_in_year"], 3000.0)
        self.assertEqual(est["remaining_annual_deductible"], 7000.0)
        self.assertTrue(est["policy_complete"])
        self.assertTrue(est["is_estimate_only"])

        # Missing policy info profile must NOT invent defaults for sum insured / deductible / copay
        incomplete = self.client.post(
            "/api/digital-twin/create",
            json={
                "patient_id": "PTW-MISSING-POL",
                "authorization_confirmed": True,
                "audit_ids": ["AUD-PY-CUR"],
                "evaluation_ids": ["EVAL-PY-CUR"],
            },
        )
        self.assertEqual(incomplete.status_code, 200, incomplete.text)
        inc_est = incomplete.json()["insurance_estimates"]
        self.assertFalse(inc_est["policy_complete"])
        self.assertIsNone(inc_est["remaining_sum_insured"])
        self.assertIsNone(inc_est["remaining_annual_deductible"])
        self.assertIn("annual_sum_insured", inc_est["missing_policy_fields"])
        self.assertIn("annual_deductible", inc_est["missing_policy_fields"])
        self.assertIn("copay_percentage", inc_est["missing_policy_fields"])
        self.assertIn("policy_year_start", inc_est["missing_policy_fields"])

        # Simulating without policy parameters must report incomplete_policy_data instead of defaulting
        inc_sim = self.client.post(
            "/api/digital-twin/simulate",
            json={
                "patient_id": "PTW-MISSING-POL",
                "scenario_name": "Unconfigured Policy Test",
                "projected_bill_amount": 30000.0,
            },
        )
        self.assertEqual(inc_sim.status_code, 200, inc_sim.text)
        inc_sim_body = inc_sim.json()
        self.assertFalse(inc_sim_body["calculation_complete"])
        self.assertEqual(inc_sim_body["risk_level"], "incomplete_policy_data")
        self.assertIsNone(inc_sim_body["projected_estimated_covered"])

    def test_what_if_simulations_isolation_guardian_separation_and_route_order(self) -> None:
        bill, _ = self._seed_synthetic_bill_and_eval(
            audit_id="AUD-SIM-1",
            bill_date="2026-08-01",
            total_bill=60000.0,
            eval_id="EVAL-SIM-1",
            covered=42300.0,
            non_covered=5000.0,
            patient_payable=12700.0,
            deductible_applied=5000.0,
            copay_applied=7700.0,
        )
        # Seed a Guardian session for the bill to verify non-double-counting separation
        session = get_session_factory()()
        try:
            gs = GuardianSession(
                session_id="GRD-SIM-1",
                audited_bill_id=bill.id,
                bill_reference="BN-AUD-SIM-1",
                session_status="awaiting_human_review",
                total_billed_amount=60000.0,
                confirmed_financial_amount=2500.0,
                potential_financial_impact=4000.0,
                unverified_amount=500.0,
                verified_baseline_amount=53000.0,
                linked_audit_id="AUD-SIM-1",
                linked_evaluation_id="EVAL-SIM-1",
            )
            session.add(gs)
            session.commit()
        finally:
            session.close()

        create_resp = self.client.post(
            "/api/digital-twin/create",
            json={
                "patient_id": "PTW-SIM-CASE",
                "provider_name": "Synthetic Assurance",
                "policy_type": "Individual Platinum",
                "network_status": "in_network",
                "policy_year_start": "2026-04-01",
                "policy_year_end": "2027-03-31",
                "annual_sum_insured": 100000.0,
                "annual_deductible": 10000.0,
                "copay_percentage": 10.0,
                "authorization_confirmed": True,
                "audit_ids": ["AUD-SIM-1"],
                "evaluation_ids": ["EVAL-SIM-1"],
                "session_ids": ["GRD-SIM-1"],
            },
        )
        self.assertEqual(create_resp.status_code, 200, create_resp.text)
        before_get = self.client.get("/api/digital-twin/PTW-SIM-CASE")
        self.assertEqual(before_get.status_code, 200)
        before_json = before_get.json()

        # Starting remaining sum insured = 100,000 - 42,300 = 57,700
        # Starting remaining deductible = 10,000 - 5,000 = 5,000
        self.assertEqual(before_json["insurance_estimates"]["remaining_sum_insured"], 57700.0)
        self.assertEqual(before_json["insurance_estimates"]["remaining_annual_deductible"], 5000.0)
        self.assertEqual(before_json["actual_verified_financials"]["total_billed_all_linked"], 60000.0)
        self.assertEqual(
            before_json["actual_verified_financials"]["guardian_confirmed_financial_amount"],
            2500.0,
        )

        # Scenario 1: Upcoming Surgery 85,000 (5,000 non-covered) -> hits sum insured cap!
        # Eligible before ded = 80,000 -> ded 5,000 -> 75,000 -> 10% copay 7,500 -> claimable 67,500
        # Capped at remaining sum insured 57,700 -> shortfall = 9,800
        # Patient out-of-pocket = 5,000 + 5,000 + 7,500 + 9,800 = 27,300
        sim1 = self.client.post(
            "/api/digital-twin/simulate",
            json={
                "patient_id": "PTW-SIM-CASE",
                "scenario_name": "Planned Orthopedic Procedure",
                "scenario_type": "planned_procedure",
                "projected_bill_amount": 85000.0,
                "projected_non_covered_amount": 5000.0,
            },
        )
        self.assertEqual(sim1.status_code, 200, sim1.text)
        s1 = sim1.json()
        self.assertTrue(s1["is_hypothetical"])
        self.assertTrue(s1["calculation_complete"])
        self.assertEqual(s1["projected_deductible_applied"], 5000.0)
        self.assertEqual(s1["projected_copay_applied"], 7500.0)
        self.assertEqual(s1["projected_estimated_covered"], 57700.0)
        self.assertEqual(s1["projected_shortfall"], 9800.0)
        self.assertEqual(s1["projected_patient_out_of_pocket"], 27300.0)
        self.assertEqual(s1["post_scenario_remaining_balance"], 0.0)
        self.assertEqual(s1["risk_level"], "high_shortfall_risk")
        self.assertAlmostEqual(
            s1["effective_bill_after_dispute"],
            s1["projected_estimated_covered"] + s1["projected_patient_out_of_pocket"],
            places=2,
        )

        # Scenario 2: Policy Tier Upgrade (Sum Insured upgraded to 250,000) -> 0 shortfall
        sim2 = self.client.post(
            "/api/digital-twin/simulate",
            json={
                "patient_id": "PTW-SIM-CASE",
                "scenario_name": "Top-Up Policy Tier Upgrade",
                "scenario_type": "policy_tier_upgrade",
                "projected_bill_amount": 85000.0,
                "projected_non_covered_amount": 5000.0,
                "override_annual_sum_insured": 250000.0,
            },
        )
        self.assertEqual(sim2.status_code, 200, sim2.text)
        s2 = sim2.json()
        self.assertEqual(s2["projected_shortfall"], 0.0)
        self.assertEqual(s2["projected_estimated_covered"], 67500.0)
        self.assertEqual(s2["projected_patient_out_of_pocket"], 17500.0)

        # Verify GET /api/digital-twin/scenarios/{patient_id} resolves without route collision
        scenarios_resp = self.client.get("/api/digital-twin/scenarios/PTW-SIM-CASE")
        self.assertEqual(scenarios_resp.status_code, 200, scenarios_resp.text)
        sc_body = scenarios_resp.json()
        self.assertEqual(len(sc_body["hypothetical_projections"]), 2)
        self.assertEqual(
            sc_body["comparison_summary"]["lowest_estimated_out_of_pocket_scenario"]["scenario_name"],
            "Top-Up Policy Tier Upgrade",
        )

        # Verify simulations NEVER mutated actual AuditedBill, InsuranceEvaluation, or GET /{patient_id}
        after_get = self.client.get("/api/digital-twin/PTW-SIM-CASE")
        self.assertEqual(after_get.status_code, 200)
        after_json = after_get.json()
        self.assertEqual(
            after_json["actual_verified_financials"],
            before_json["actual_verified_financials"],
        )
        self.assertEqual(
            after_json["insurance_estimates"]["remaining_sum_insured"],
            before_json["insurance_estimates"]["remaining_sum_insured"],
        )

        session = get_session_factory()()
        try:
            persisted_bill = session.scalar(
                select(AuditedBill).where(AuditedBill.audit_id == "AUD-SIM-1")
            )
            self.assertEqual(persisted_bill.total_bill_amount, 60000.0)
        finally:
            session.close()

    def test_additive_alembic_migration_0005_upgrade_and_downgrade(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "migration_test_0005.db"
            cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
            cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
            cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")

            command.upgrade(cfg, "head")
            engine = create_engine(f"sqlite:///{db_path.as_posix()}")
            try:
                tables = set(inspect(engine).get_table_names())
                self.assertIn("digital_twin_profiles", tables)
                self.assertIn("digital_twin_record_links", tables)
                self.assertIn("digital_twin_scenarios", tables)
                self.assertIn("guardian_sessions", tables)
                self.assertIn("audited_bills", tables)
            finally:
                engine.dispose()

            command.downgrade(cfg, "0004_agentic_guardian")
            engine2 = create_engine(f"sqlite:///{db_path.as_posix()}")
            try:
                tables_after = set(inspect(engine2).get_table_names())
                self.assertNotIn("digital_twin_profiles", tables_after)
                self.assertNotIn("digital_twin_record_links", tables_after)
                self.assertNotIn("digital_twin_scenarios", tables_after)
                self.assertIn("guardian_sessions", tables_after)
                self.assertIn("audited_bills", tables_after)
            finally:
                engine2.dispose()

    def test_simulate_75000_inr_whole_number_regression(self) -> None:
        """Regression test verifying ₹75,000 (and any valid whole INR amount) simulates cleanly without step/min rejection."""
        created = self.client.post(
            "/api/digital-twin/create",
            json={
                "patient_id": "PTW-REG-75000",
                "provider_name": "Synthetic Health Insurer",
                "policy_type": "Comprehensive Individual",
                "network_status": "in_network",
                "policy_year_start": "2026-04-01",
                "policy_year_end": "2027-03-31",
                "annual_sum_insured": 300000.0,
                "annual_deductible": 10000.0,
                "copay_percentage": 10.0,
                "authorization_confirmed": False,
            },
        )
        self.assertEqual(created.status_code, 200, created.text)

        sim_75000 = self.client.post(
            "/api/digital-twin/simulate",
            json={
                "patient_id": "PTW-REG-75000",
                "scenario_name": "Planned Elective Procedure (75000 INR)",
                "scenario_type": "planned_procedure",
                "projected_bill_amount": 75000,
                "projected_non_covered_amount": 5000,
            },
        )
        self.assertEqual(sim_75000.status_code, 200, sim_75000.text)
        body = sim_75000.json()
        self.assertEqual(body["projected_bill_amount"], 75000.0)
        self.assertEqual(body["projected_deductible_applied"], 10000.0)
        self.assertEqual(body["projected_copay_applied"], 6000.0)
        self.assertEqual(body["projected_estimated_covered"], 54000.0)
        self.assertEqual(body["projected_patient_out_of_pocket"], 21000.0)
        self.assertEqual(body["post_scenario_remaining_balance"], 246000.0)

        sim_75001 = self.client.post(
            "/api/digital-twin/simulate",
            json={
                "patient_id": "PTW-REG-75000",
                "scenario_name": "Custom Amount (75001 INR)",
                "scenario_type": "custom_what_if",
                "projected_bill_amount": 75001,
                "projected_non_covered_amount": 0,
            },
        )
        self.assertEqual(sim_75001.status_code, 200, sim_75001.text)
        self.assertEqual(sim_75001.json()["projected_bill_amount"], 75001.0)

        # Verify frontend simulator INR input uses step="1" with min="1" so 75000 passes HTML5 step constraint
        simulator_jsx = (
            _BACKEND_DIR.parent
            / "frontend"
            / "src"
            / "components"
            / "digitalTwin"
            / "WhatIfSimulatorPanel.jsx"
        ).read_text(encoding="utf-8")
        self.assertIn('min="1"\n              step="1"', simulator_jsx.replace("\r\n", "\n"))
        self.assertNotIn('step="100"', simulator_jsx)


if __name__ == "__main__":
    unittest.main()
