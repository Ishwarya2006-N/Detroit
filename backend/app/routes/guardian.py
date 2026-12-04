"""API endpoints for Innovation 2: Agentic AI Pre-Bill Guardian."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.guardian import (
    GuardianAgentResultsResponseSchema,
    GuardianReviewRequestSchema,
    GuardianSessionResponseSchema,
    GuardianStartRequestSchema,
)
from app.services.guardian_orchestrator import (
    get_guardian_agent_results,
    get_guardian_session,
    start_guardian_session,
    submit_guardian_review,
)

router = APIRouter(prefix="/guardian", tags=["Pre-Bill Guardian"])


@router.post(
    "/start",
    response_model=GuardianSessionResponseSchema,
    summary="Start the 5-agent Pre-Bill Guardian StateGraph workflow",
)
async def start_guardian_workflow(
    payload: GuardianStartRequestSchema,
    db: Session = Depends(get_db),
) -> GuardianSessionResponseSchema:
    """Run all 5 Guardian agents deterministically and pause for mandatory human review."""
    return start_guardian_session(payload, db=db)


@router.post(
    "/review",
    response_model=GuardianSessionResponseSchema,
    summary="Submit mandatory human review approval or clarification decision",
)
async def review_guardian_session(
    payload: GuardianReviewRequestSchema,
    db: Session = Depends(get_db),
) -> GuardianSessionResponseSchema:
    """Persist human reviewer decision without auto-approving disputes or rejecting claims/payments."""
    return submit_guardian_review(payload, db=db)


@router.get(
    "/agent-results/{session_id}",
    response_model=GuardianAgentResultsResponseSchema,
    summary="Get detailed outputs from all 5 specialist agents for a session",
)
async def fetch_guardian_agent_results(
    session_id: str,
    db: Session = Depends(get_db),
) -> GuardianAgentResultsResponseSchema:
    """Return ordered outputs produced by Clinical Evidence, Billing Validation, Insurance Analysis, Financial Impact, and Documentation agents."""
    return get_guardian_agent_results(session_id, db=db)


@router.get(
    "/{session_id}",
    response_model=GuardianSessionResponseSchema,
    summary="Get persisted Pre-Bill Guardian session state",
)
async def fetch_guardian_session(
    session_id: str,
    db: Session = Depends(get_db),
) -> GuardianSessionResponseSchema:
    """Return persisted Guardian orchestration summary, separated INR financial breakdown, and human review status."""
    return get_guardian_session(session_id, db=db)
