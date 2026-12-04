"""Pydantic schemas for Audit History and Audit Reports (Task 7)."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

from app.schemas.audit import AuditFindingSchema

DisputeLinkStatus = Literal["Not Generated", "Draft", "Approved"]


class AuditHistoryRecordSchema(BaseModel):
    """Single in-memory audit history record."""

    audit_id: str
    hospital_name: str | None = None
    bill_number: str | None = None
    bill_date: str | None = None
    total_bill_amount: float = Field(ge=0)
    audited_line_items_count: int = Field(ge=0)
    flagged_findings_count: int = Field(ge=0)
    confirmed_findings_count: int = Field(ge=0)
    needs_review_findings_count: int = Field(ge=0)
    dismissed_findings_count: int = Field(ge=0)
    potential_disputed_amount: float = Field(ge=0)
    confirmed_disputed_amount: float = Field(ge=0)
    audit_timestamp: datetime
    audit_status: str
    dispute_id: str | None = None
    dispute_status: DisputeLinkStatus = "Not Generated"
    category_counts: dict[str, int] = Field(default_factory=dict)
    severity_counts: dict[str, int] = Field(default_factory=dict)
    is_sample_preview: bool = False


class AuditHistoryDetailSchema(AuditHistoryRecordSchema):
    """Detailed audit history record including individual findings."""

    findings: list[AuditFindingSchema] = Field(default_factory=list)


class AuditHistoryListResponseSchema(BaseModel):
    """Response payload for GET /api/history."""

    storage_mode: str = "in_memory"
    storage_notice: str
    currency: str = "INR"
    currency_symbol: str = "₹"
    total_count: int
    records: list[AuditHistoryRecordSchema] = Field(default_factory=list)


class AuditHistorySummarySchema(BaseModel):
    """Aggregate summary for GET /api/history/summary and GET /api/reports/summary."""

    storage_mode: str = "in_memory"
    storage_notice: str
    currency: str = "INR"
    currency_symbol: str = "₹"
    total_bills_audited: int = 0
    total_billed_amount: float = 0.0
    total_flagged_findings: int = 0
    confirmed_findings: int = 0
    pending_review_findings: int = 0
    dismissed_findings: int = 0
    total_potential_disputed_amount: float = 0.0
    total_confirmed_disputed_amount: float = 0.0
    audit_status_distribution: dict[str, int] = Field(default_factory=dict)
    category_distribution: dict[str, int] = Field(default_factory=dict)
    daily_activity: list[dict] = Field(default_factory=list)
