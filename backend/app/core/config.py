from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    jwt_secret_key: str
    jwt_access_token_minutes: int = 30
    upload_dir: Path = Path("./data/uploads")
    max_upload_size_bytes: int = 25 * 1024 * 1024
    cors_origins_raw: str = "http://localhost:5173,http://127.0.0.1:5173"
    mlflow_tracking_uri: str | None = None
    mlflow_experiment_prefix: str = "autonomous-ml"
    max_training_workers: int = 2
    training_estimator_jobs: int = 1

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters")
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
