"""Schema definitions for health check responses."""

from datetime import datetime
from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Response model for the backend health-check endpoint."""

    status: str
    service: str
    version: str
    environment: str
    timestamp: datetime
    database_status: str = "connected"
    storage_mode: str = "sqlite_fallback"
    database_dialect: str = "sqlite"
