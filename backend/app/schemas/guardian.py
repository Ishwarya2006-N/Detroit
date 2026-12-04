"""Pydantic v2 schemas for Innovation 2: Agentic AI Pre-Bill Guardian."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.audit import (
    AuditBillHeaderInputSchema,
    AuditLineItemInputSchema,
)
from app.schemas.insurance import InsurancePolicyInputSchema

GuardianAgentKey = Literal[
    "clinical_evidence",
    "billing_validation",
    "insurance_analysis",
    "financial_impact",
    "documentation",
]

GuardianAgentStatus = Literal[
    "completed",
    "warning",
    "skipped",
    "awaiting_human_review",
    "failed",
]

GuardianReviewDecision = Literal[
    "approved_for_dispute_prep",
    "hold_for_clarification",
    "approved_for_settlement",
    "request_more_evidence",
]

GuardianSessionStatus = Literal[
    "awaiting_human_review",
    "approved_for_dispute_prep",
    "hold_for_clarification",
    "approved_for_settlement",
    "more_evidence_requested",
]


class GuardianStartRequestSchema(BaseModel):
    """Request payload for POST /api/guardian/start."""

    bill_id: str | None = Field(default=None, max_length=64)
    audit_id: str | None = Field(default=None, max_length=64)
    header: AuditBillHeaderInputSchema | None = None
    line_items: list[AuditLineItemInputSchema] | None = None
    document_ids: list[str] | None = None
    policy: InsurancePolicyInputSchema | None = None
    generate_dispute_draft: bool = True


class FinancialBucketItemSchema(BaseModel):
    """Single item-level financial attribution preventing double counting."""

    item_id: str
    service_name: str
    billed_amount: float = Field(ge=0)
    attributed_amount: float = Field(ge=0)
    bucket: Literal["confirmed", "potential", "unverified"]
    source_reason: str
    source_agents: list[str] = Field(default_factory=list)


class FinancialImpactBreakdownSchema(BaseModel):
    """Strict separation of confirmed, potential, and unverified financial amounts in INR (₹)."""

    currency: str = "INR"
    currency_symbol: str = "₹"
    total_billed_amount: float = Field(ge=0)
    confirmed_financial_amounts: float = Field(ge=0)
    potential_financial_impact: float = Field(ge=0)
    unverified_amounts: float = Field(ge=0)
    verified_baseline_amount: float = Field(ge=0)
    confirmed_items: list[FinancialBucketItemSchema] = Field(default_factory=list)
    potential_items: list[FinancialBucketItemSchema] = Field(default_factory=list)
    unverified_items: list[FinancialBucketItemSchema] = Field(default_factory=list)
    double_counting_prevented: bool = True
    methodology_note: str


class GuardianAgentResultSchema(BaseModel):
    """Structured execution record for one specialist agent in the StateGraph."""

    execution_order: int
    agent_key: GuardianAgentKey
    agent_name: str
    status: GuardianAgentStatus
    duration_ms: float = 0.0
    summary: str
    highlights: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    output_payload: dict = Field(default_factory=dict)
    created_at: datetime


class GuardianActionItemSchema(BaseModel):
    """Actionable item requiring explicit human reviewer judgment prior to payment or dispute."""

    action_id: str
    priority: Literal["high", "medium", "low"]
    source_agent: str
    title: str
    description: str
    amount_inr: float | None = None
    requires_human_decision: bool = True


class GuardianReviewRecordSchema(BaseModel):
    """Recorded human reviewer decision on a Guardian session."""

    review_id: str
    decision: GuardianReviewDecision
    reviewer_role: str
    reviewer_note: str | None = None
    approved_action_ids: list[str] = Field(default_factory=list)
    decided_at: datetime


class GuardianSessionResponseSchema(BaseModel):
    """Full Guardian orchestration session state returned by /start, /{session_id}, and /review."""

    session_id: str
    bill_id: str
    orchestrator_engine: str = "deterministic_state_graph"
    session_status: GuardianSessionStatus
    readiness_status: str
    human_approval_required: bool = True
    human_approved: bool = False
    safety_notice: str
    currency: str = "INR"
    currency_symbol: str = "₹"
    financial_impact: FinancialImpactBreakdownSchema
    linked_audit_id: str | None = None
    linked_evaluation_id: str | None = None
    linked_dispute_id: str | None = None
    execution_dag: dict = Field(default_factory=dict)
    action_checklist: list[GuardianActionItemSchema] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    reviews: list[GuardianReviewRecordSchema] = Field(default_factory=list)
    agent_results: list[GuardianAgentResultSchema] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class GuardianAgentResultsResponseSchema(BaseModel):
    """Response payload for GET /api/guardian/agent-results/{session_id}."""

    session_id: str
    bill_id: str
    session_status: GuardianSessionStatus
    orchestrator_engine: str = "deterministic_state_graph"
    total_agents: int = 5
    agent_results: list[GuardianAgentResultSchema] = Field(default_factory=list)


class GuardianReviewRequestSchema(BaseModel):
    """Mandatory human review decision payload for POST /api/guardian/review."""

    session_id: str = Field(..., min_length=1, max_length=64)
    decision: GuardianReviewDecision
    reviewer_role: str = Field(default="Billing Reviewer", min_length=1, max_length=100)
    reviewer_note: str | None = Field(default=None, max_length=1000)
    approved_action_ids: list[str] = Field(default_factory=list)
