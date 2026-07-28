from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "商策AI MerchLab"
    app_version: str = "0.1.0"
    database_url: str = Field(default=f"sqlite:///{ROOT_DIR / 'merchlab.db'}")
    upload_dir: Path = Field(default=ROOT_DIR / "storage" / "uploads")
    demo_data_dir: Path = Field(default=ROOT_DIR / "sample_data")
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    default_tenant_id: str = "local-dev"

    class Config:
        env_file = ROOT_DIR.parent / ".env"
        env_prefix = "MERCHLAB_"


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    return settings
