"""
PROMETHEUS v3.0 - Core Configuration Module
Manejo centralizado de configuración con validación Pydantic
"""

from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class PrometheusConfig(BaseSettings):
    """Configuración centralizada con validación y type safety."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore")

    # === CORE SETTINGS ===
    prometheus_env: str = Field(default="development", description="Entorno de ejecución")
    prometheus_log_level: str = Field(default="INFO", description="Nivel de logging")

    # === PATHS ===
    knowledge_base_root: Path = Field(
        default=Path("d:/01_Capital_Workstation/06_Knowledge_Base"), description="Raíz de Knowledge Base"
    )
    hunting_log_db: Path = Field(
        default=Path(
            "d:/01_Capital_Workstation/02_Code/05_Deep_Researcher_Prometheus/01_Data/03_Processed/hunting_log.sqlite"
        ),
        description="Base de datos de auditoría",
    )

    # === QUOTAS & LIMITS ===
    max_downloads_per_day: int = Field(default=50, ge=1, le=1000)
    max_concurrent_downloads: int = Field(default=5, ge=1, le=20)
    max_retries: int = Field(default=3, ge=1, le=10)
    circuit_breaker_failure_threshold: int = Field(default=3, ge=1)
    circuit_breaker_timeout_seconds: int = Field(default=86400, ge=60)  # 24h

    # === FILTERS ===
    max_publication_age_months: int = Field(default=24, ge=1, le=60)
    min_language_confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    supported_languages: List[str] = Field(default=["en", "ru", "zh"])

    # === STEALTH ===
    min_delay_seconds: float = Field(default=2.0, ge=0.5)
    max_delay_seconds: float = Field(default=8.0, ge=1.0)
    jitter_enabled: bool = Field(default=True)
    user_agent_rotation: bool = Field(default=True)

    # === SOURCES ===
    priority_sources: List[str] = Field(default=["arxiv", "unpaywall", "core", "crossref"])
    scihub_enabled: bool = Field(default=False, description="FALLBACK ONLY")
    scihub_mirrors: List[str] = Field(default=["https://sci-hub.se", "https://sci-hub.st"])

    # === OCR ===
    ocr_enabled: bool = Field(default=True)
    tesseract_path: str = Field(default="/usr/bin/tesseract")

    # === METADATA ===
    crossref_api_email: str = Field(default="")
    enable_metadata_enrichment: bool = Field(default=True)

    # === SANDBOX ===
    enable_sandbox_validation: bool = Field(default=True)
    auto_archive_failed_downloads: bool = Field(default=True)
    failed_download_retention_days: int = Field(default=3, ge=1)

    # === DIRECTORIES (derived properties) ===
    @property
    def incoming_dir(self) -> Path:
        """Directorio de cuarentena."""
        return self.knowledge_base_root / "Reference" / "Incoming"

    @property
    def papers_dir(self) -> Path:
        """Directorio de papers validados."""
        return self.knowledge_base_root / "Reference" / "Papers"

    @property
    def books_dir(self) -> Path:
        """Directorio de libros validados."""
        return self.knowledge_base_root / "Reference" / "Books"

    @property
    def intelligence_dir(self) -> Path:
        """Directorio de inteligencia (markdown)."""
        return self.knowledge_base_root / "Reference" / "Intelligence"

    def ensure_directories(self) -> None:
        """Crear directorios si no existen."""
        for dir_path in [
            self.incoming_dir,
            self.papers_dir,
            self.books_dir,
            self.intelligence_dir,
            self.hunting_log_db.parent,
        ]:
            dir_path.mkdir(parents=True, exist_ok=True)


# Singleton global
config = PrometheusConfig()
