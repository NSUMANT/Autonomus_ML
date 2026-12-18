from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import router as auth_router
from app.api.datasets import router as datasets_router
from app.api.models import router as models_router
from app.api.training import recover_training_workers, router as training_router
from app.api.visualizations import router as visualizations_router
from app.api.preprocessing import router as preprocessing_router
from app.api.monitoring import router as monitoring_router
from app.core.config import settings
from app.api.dependencies import DbSession

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        recover_training_workers()
    except Exception:
        # Database readiness/operational health endpoints own startup status;
        # a recovery query failure must be visible without masking the root API.
        logger.exception("Training worker recovery failed during startup")
    yield


app = FastAPI(title="Autonomous ML Engineer API", version="0.2.0", lifespan=lifespan)

READINESS_API_VERSION = "1"

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth_router)
app.include_router(datasets_router)
app.include_router(visualizations_router)
app.include_router(preprocessing_router)
app.include_router(training_router)
app.include_router(models_router)
app.include_router(monitoring_router)


@app.get("/", tags=["health"])
def home() -> dict[str, str]:
    return {"message": "Autonomous ML Engineer API is running!"}


@app.get("/health/ready", tags=["health"])
def readiness(db: DbSession) -> dict[str, object]:
    """Identify this API instance and confirm its required database is usable."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.warning("Readiness check failed: database unavailable (%s)", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail={"code": "database_unavailable", "message": "The application database is not ready."},
        ) from error
    return {
        "status": "ready",
        "service": "autonomousml-api",
        "api_version": READINESS_API_VERSION,
        "dependencies": {"database": "available"},
    }
