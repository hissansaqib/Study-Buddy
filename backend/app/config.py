import os
from pathlib import Path
from pydantic_settings import BaseSettings


def default_data_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "StudyBuddy" / "data"
    return Path.home() / ".studybuddy" / "data"


class Settings(BaseSettings):
    app_name: str = "Study Buddy API"
    app_version: str = "0.1.0"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    db_path: str | None = None

    @property
    def resolved_db_path(self) -> Path:
        if self.db_path:
            return Path(self.db_path)
        return default_data_dir() / "study_buddy.db"

    @property
    def sqlalchemy_database_url(self) -> str:
        return f"sqlite:///{self.resolved_db_path.as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    model_config = {"env_prefix": "STUDY_BUDDY_", "extra": "ignore"}


settings = Settings()
