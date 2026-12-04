"""Health check endpoint."""

from datetime import datetime, timezone
from fastapi import APIRouter

from app.config import get_settings
from app.database import check_database_connection, get_storage_status
from app.schemas.health import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse, summary="Backend health check")
async def health_check() -> HealthResponse:
    """Return current backend health status, database connectivity, and metadata."""
    settings = get_settings()
    _ok, db_status = check_database_connection()
    storage = get_storage_status()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(timezone.utc),
        database_status=db_status,
        storage_mode=str(storage["storage_mode"]),
        database_dialect=str(storage["database_dialect"]),
    )
