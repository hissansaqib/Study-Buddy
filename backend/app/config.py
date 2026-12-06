from pathlib import Path
from pydantic_settings import BaseSettings
from app.storage_paths import StoragePaths, resolve_storage_paths


class Settings(BaseSettings):
    app_name: str = "Study Buddy API"
    app_version: str = "0.1.0"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    db_path: str | None = None
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    ollama_timeout_seconds: float = 30.0

    @property
    def storage_paths(self) -> StoragePaths:
        return resolve_storage_paths()

    @property
    def resolved_db_path(self) -> Path:
        return self.storage_paths.db_path

    @property
    def sqlalchemy_database_url(self) -> str:
        return self.storage_paths.database_url

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    model_config = {"env_prefix": "STUDY_BUDDY_", "extra": "ignore"}


settings = Settings()
