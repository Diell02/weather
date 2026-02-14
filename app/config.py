from __future__ import annotations

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    owm_api_key: str = Field(validation_alias="OWM_API_KEY")
    owm_base_url: str = Field(default="https://api.openweathermap.org", validation_alias="OWM_BASE_URL")

    cache_ttl_seconds: int = Field(default=300, validation_alias="CACHE_TTL_SECONDS")
    request_timeout_seconds: float = Field(default=6.0, validation_alias="REQUEST_TIMEOUT_SECONDS")

    data_dir: Path = Field(default=Path("/data"), validation_alias="DATA_DIR")
    sqlite_path: Path = Field(default=Path("/data/events.db"), validation_alias="SQLITE_PATH")

    rate_limit_per_minute: int = Field(default=0, validation_alias="RATE_LIMIT_PER_MINUTE")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)
