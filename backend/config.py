"""
Application configuration — loads from .env file or environment variables.
"""

import os
from pathlib import Path
from pydantic_settings import BaseSettings
from dotenv import load_dotenv

# Load .env from project root
PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Groq API
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GROQ_FALLBACK_MODEL: str = "llama-3.1-8b-instant"
    GROQ_VISION_MODEL: str = "llama-3.2-11b-vision-preview"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = False

    # File Upload
    MAX_FILE_SIZE_MB: int = 10
    ALLOWED_EXTENSIONS: str = "pdf,jpg,jpeg,png"
    UPLOAD_TIMEOUT_SECONDS: int = 240

    # Google Sheets
    GOOGLE_SHEET_ID: str = "1B4ze7z-WpmbT6xAkHx-8jH3e1VY8ogmlyaJ798Wq7ZI"

    # Paths
    TEMPLATE_PATH: str = str(PROJECT_ROOT / "templates" / "solar_load_template.xlsx")
    UPLOAD_DIR: str = str(PROJECT_ROOT / "uploads")
    OUTPUT_DIR: str = str(PROJECT_ROOT / "output")

    @property
    def max_file_size_bytes(self) -> int:
        return self.MAX_FILE_SIZE_MB * 1024 * 1024

    @property
    def allowed_extensions_list(self) -> list[str]:
        return [ext.strip().lower() for ext in self.ALLOWED_EXTENSIONS.split(",")]

    class Config:
        env_file = str(PROJECT_ROOT / ".env")
        env_file_encoding = "utf-8"


settings = Settings()

# Ensure directories exist
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.OUTPUT_DIR, exist_ok=True)
