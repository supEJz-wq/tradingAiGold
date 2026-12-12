import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api.analysis import router as analysis_router
from app.api.backtesting import router as backtesting_router
from app.api.brain import router as brain_router
from app.api.demo_trading import router as demo_trading_router
from app.api.health import router as health_router
from app.api.market_data import router as market_data_router
from app.api.news import router as news_router
from app.api.risk import router as risk_router
from app.api.signals import router as signals_router
from app.api.training import router as training_router
from app.core.config import get_settings
from app.core.frontend import mount_frontend
from app.core.logging import configure_logging
from app.services.signals.monitor import signal_monitor

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info(
        "Starting %s v%s (%s)",
        settings.app_name,
        settings.app_version,
        settings.app_env,
    )
    yield
    signal_monitor.stop()
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="GoldAI personal XAU/USD trading and analysis backend API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)

app.include_router(health_router, prefix="/api/v1")
app.include_router(market_data_router, prefix="/api/v1")
app.include_router(analysis_router, prefix="/api/v1")
app.include_router(training_router, prefix="/api/v1")
app.include_router(backtesting_router, prefix="/api/v1")
app.include_router(risk_router, prefix="/api/v1")
app.include_router(signals_router, prefix="/api/v1")
app.include_router(demo_trading_router, prefix="/api/v1")
app.include_router(brain_router, prefix="/api/v1")
app.include_router(news_router, prefix="/api/v1")

# Phase 10 personal release: serve the built frontend from the same process.
mount_frontend(app, Path(__file__).resolve().parents[2] / "frontend" / "dist")
