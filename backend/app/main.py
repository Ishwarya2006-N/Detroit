"""FastAPI entry point and application factory for MediAudit AI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import init_db
from app.routes.audit import router as audit_router
from app.routes.bills import router as bills_router
from app.routes.digital_twin import router as digital_twin_router
from app.routes.disputes import router as disputes_router
from app.routes.evidence import router as evidence_router
from app.routes.guardian import router as guardian_router
from app.routes.health import router as health_router
from app.routes.history import router as history_router
from app.routes.insurance import router as insurance_router
from app.routes.reports import router as reports_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database metadata for local fallback/test environments on startup."""
    init_db()
    yield


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Smart Hospital Bill Auditing Before You Pay.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health_router, prefix="/api", tags=["Health"])
    application.include_router(bills_router, prefix="/api")
    application.include_router(audit_router, prefix="/api")
    application.include_router(insurance_router, prefix="/api")
    application.include_router(disputes_router, prefix="/api")
    application.include_router(history_router, prefix="/api")
    application.include_router(reports_router, prefix="/api")
    application.include_router(evidence_router, prefix="/api")
    application.include_router(guardian_router, prefix="/api")
    application.include_router(digital_twin_router, prefix="/api")

    @application.get("/", tags=["Root"])
    async def root() -> dict[str, str]:
        """Return basic API metadata."""
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "health": "/api/health",
        }

    return application


app = create_app()
