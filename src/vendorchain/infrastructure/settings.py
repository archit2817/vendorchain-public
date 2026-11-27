from __future__ import annotations

import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VENDORCHAIN_", env_file=".env", extra="ignore")

    database_url: str = ""
    secret_key: str = "dev-only-change-me"
    session_hours: int = 12
    max_vendors_per_org: int = 200
    max_edges_per_org: int = 500
    data_dir: str = ""

    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        db_path = repo_root() / "data" / "vendorchain.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_path}"

    def resolved_data_dir(self) -> Path:
        if self.data_dir:
            return Path(self.data_dir)
        return repo_root() / "data"


def get_settings() -> Settings:
    return Settings()


def ensure_secret() -> str:
    key = os.environ.get("VENDORCHAIN_SECRET_KEY") or get_settings().secret_key
    return key
