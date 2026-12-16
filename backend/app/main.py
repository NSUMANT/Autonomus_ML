from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth import router as auth_router
from app.api.datasets import router as datasets_router
from app.api.models import router as models_router
from app.api.training import router as training_router
from app.api.visualizations import router as visualizations_router
from app.api.preprocessing import router as preprocessing_router
from app.api.monitoring import router as monitoring_router
from app.core.config import settings

app = FastAPI(title="Autonomous ML Engineer API", version="0.2.0")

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
