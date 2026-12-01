from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Invoice & Bill Extractor"
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    MAX_FILE_SIZE_MB: int = 20

    # PDF / OCR extraction settings
    OCR_DPI: int = 200
    SCANNED_TEXT_THRESHOLD: int = 25


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
