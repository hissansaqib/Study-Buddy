from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings
from app.storage_paths import StoragePaths, normalize_path, resolve_storage_paths


class Settings(BaseSettings):
    app_name: str = "Study Buddy API"
    app_version: str = "0.1.0"
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    db_path: str | None = None
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5-coder:3b"
    ollama_timeout_seconds: float = 120.0
    ollama_stream_read_timeout_seconds: float = Field(default=45.0, ge=5.0, le=120.0)
    ollama_num_ctx: int = 8192
    ai_max_output_tokens: int = Field(default=1024, ge=128, le=4096)
    ai_max_concurrent: int = Field(default=1, ge=1, le=4)
    ai_interactive_wait_seconds: float = Field(default=4.0, ge=0.0, le=15.0)
    sandbox_runtime: str | None = None
    sandbox_python_image: str = (
        "docker.io/library/python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
    )
    sandbox_cpp_image: str = (
        "docker.io/library/gcc@sha256:6c530332472c90f01c645c37b849518d5d26e450ff7812d49ace44fade708727"
    )
    sandbox_java_image: str = (
        "docker.io/library/eclipse-temurin@sha256:eb239215d8ac266fa3bee3a79b24274dcfb53ce7e762d24d2147685435b1aaec"
    )
    sandbox_temp_root: str | None = None
    pdfs_dir: str | None = None
    pdf_max_bytes: int = 20 * 1024 * 1024
    pdf_total_quota_bytes: int = 200 * 1024 * 1024
    pdf_max_pages: int = 400
    pdf_max_extracted_chars: int = 1_500_000
    stt_enabled: bool = True
    stt_model_size: str = "base.en"
    stt_models_dir: str | None = None

    @property
    def storage_paths(self) -> StoragePaths:
        return resolve_storage_paths()

    @property
    def resolved_db_path(self) -> Path:
        return self.storage_paths.db_path

    @property
    def resolved_stt_models_dir(self) -> Path:
        if self.stt_models_dir and self.stt_models_dir.strip():
            return normalize_path(self.stt_models_dir)
        return self.storage_paths.stt_models_dir

    @property
    def sqlalchemy_database_url(self) -> str:
        return self.storage_paths.database_url

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    model_config = {"env_prefix": "STUDY_BUDDY_", "extra": "ignore"}


settings = Settings()
