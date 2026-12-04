"""API endpoints for Innovation 3: Patient Financial Digital Twin."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.digital_twin import (
    DigitalTwinCreateRequestSchema,
    DigitalTwinProfileResponseSchema,
    DigitalTwinScenariosResponseSchema,
    DigitalTwinSimulateRequestSchema,
    ScenarioCalculationSchema,
)
from app.services.digital_twin_service import (
    create_or_update_digital_twin,
    get_digital_twin_profile,
    list_digital_twin_scenarios,
    simulate_financial_scenario,
)

router = APIRouter(prefix="/digital-twin", tags=["Patient Financial Digital Twin"])


@router.post(
    "/create",
    response_model=DigitalTwinProfileResponseSchema,
    summary="Create pseudonymous Patient Financial Digital Twin and attach authorised records",
)
async def create_digital_twin(
    payload: DigitalTwinCreateRequestSchema,
    db: Session = Depends(get_db),
) -> DigitalTwinProfileResponseSchema:
    """Create or update a pseudonymous financial profile after verifying explicit linking authorisation."""
    return create_or_update_digital_twin(payload, db=db)


@router.post(
    "/simulate",
    response_model=ScenarioCalculationSchema,
    summary="Run hypothetical What-If financial scenario simulation",
)
async def run_digital_twin_simulation(
    payload: DigitalTwinSimulateRequestSchema,
    db: Session = Depends(get_db),
) -> ScenarioCalculationSchema:
    """Run a non-destructive What-If projection against current remaining balance without altering actual records."""
    return simulate_financial_scenario(payload, db=db)


@router.get(
    "/scenarios/{patient_id}",
    response_model=DigitalTwinScenariosResponseSchema,
    summary="Get persisted What-If scenarios and comparison baseline for a pseudonymous patient",
)
async def fetch_digital_twin_scenarios(
    patient_id: str,
    db: Session = Depends(get_db),
) -> DigitalTwinScenariosResponseSchema:
    """Return actual verified baseline alongside hypothetical What-If scenarios for comparison."""
    return list_digital_twin_scenarios(patient_id, db=db)


@router.get(
    "/{patient_id}",
    response_model=DigitalTwinProfileResponseSchema,
    summary="Get Patient Financial Digital Twin baseline, linked records, and policy utilisation",
)
async def fetch_digital_twin(
    patient_id: str,
    db: Session = Depends(get_db),
) -> DigitalTwinProfileResponseSchema:
    """Return actual verified expenses and estimated policy utilisation strictly separated from simulations."""
    return get_digital_twin_profile(patient_id, db=db)
