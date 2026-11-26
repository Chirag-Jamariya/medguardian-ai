from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str
    session_secret: str = Field(min_length=32)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_fallback_model: str = ""
    gemini_verify_ocr_with_images: bool = True
    gemini_max_attempts: int = 3
    gemini_timeout_seconds: float = 90.0

    model_path: Path = BACKEND_DIR.parent / "modal"
    upload_dir: Path = BACKEND_DIR / "storage" / "uploads"
    max_upload_bytes: int = 10 * 1024 * 1024
    max_pdf_pages: int = 20

    ocr_lang: str = "eng"
    ocr_timeout_seconds: int = 120

    session_ttl_hours: int = 12
    cookie_secure: bool = True
    frontend_origin: str = "http://localhost:3000"

    def resolved_model_path(self) -> Path:
        p = self.model_path
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()

    def resolved_upload_dir(self) -> Path:
        p = self.upload_dir
        return p if p.is_absolute() else (BACKEND_DIR / p).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
