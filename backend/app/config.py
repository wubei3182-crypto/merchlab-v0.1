from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "商策AI MerchLab"
    app_version: str = Field(default="0.1.1", validation_alias=AliasChoices("MERCHLAB_APP_VERSION", "APP_VERSION"))
    database_url: str = Field(default=f"sqlite:///{ROOT_DIR / 'merchlab.db'}", validation_alias=AliasChoices("MERCHLAB_DATABASE_URL", "DATABASE_URL"))
    upload_dir: Path = Field(default=ROOT_DIR / "storage" / "uploads", validation_alias=AliasChoices("MERCHLAB_UPLOAD_DIR", "STORAGE_PATH"))
    demo_data_dir: Path = Field(default=ROOT_DIR / "sample_data")
    cors_origins: str = Field(default="http://localhost:3000,http://127.0.0.1:3000", validation_alias=AliasChoices("MERCHLAB_CORS_ORIGINS", "CORS_ORIGINS"))
    default_tenant_id: str = "local-dev"
    public_demo_mode: bool = Field(default=False, validation_alias=AliasChoices("MERCHLAB_PUBLIC_DEMO_MODE", "PUBLIC_DEMO_MODE"))
    demo_data_retention_hours: int = Field(default=24, validation_alias=AliasChoices("MERCHLAB_DEMO_DATA_RETENTION_HOURS", "DEMO_DATA_RETENTION_HOURS"))
    max_upload_mb: int = Field(default=5, validation_alias=AliasChoices("MERCHLAB_MAX_UPLOAD_MB", "MAX_UPLOAD_MB"))
    max_upload_rows: int = Field(default=5000, validation_alias=AliasChoices("MERCHLAB_MAX_UPLOAD_ROWS", "MAX_UPLOAD_ROWS"))
    max_demo_shops_per_session: int = Field(default=3)

    class Config:
        env_file = ROOT_DIR / ".env"
        env_prefix = "MERCHLAB_"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    return settings
