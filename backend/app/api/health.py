import logging
from datetime import datetime, timezone

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.database.session import check_database_connection
from app.schemas.health import DatabaseHealthResponse, HealthResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Verify FastAPI service liveness."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp_utc=datetime.now(timezone.utc),
    )


@router.get(
    "/db",
    response_model=DatabaseHealthResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": DatabaseHealthResponse}},
)
def get_database_health() -> DatabaseHealthResponse | JSONResponse:
    """Verify SQL Server GoldAI_DB connectivity without exposing credentials."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    try:
        connected = check_database_connection()
        if not connected:
            raise RuntimeError("Database health query did not return expected result.")
        return DatabaseHealthResponse(
            status="ok",
            database="connected",
            database_name=settings.db_name,
            timestamp_utc=now,
        )
    except Exception as exc:
        logger.error("Database health check failed: %s", type(exc).__name__)
        payload = DatabaseHealthResponse(
            status="error",
            database="disconnected",
            database_name=settings.db_name,
            timestamp_utc=now,
            detail="Unable to connect to SQL Server database.",
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )

