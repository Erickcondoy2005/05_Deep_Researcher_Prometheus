"""
PROMETHEUS v3.0 - Database Models & Audit Log
SQLAlchemy async models para trazabilidad completa
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import JSON, DateTime, Float, Integer, String
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base para todos los modelos."""

    pass


class DownloadStatus(str, Enum):
    """Estados posibles de un download."""

    QUEUED = "QUEUED"
    IN_PROGRESS = "IN_PROGRESS"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CIRCUIT_OPEN = "CIRCUIT_OPEN"


class SourceType(str, Enum):
    """Tipos de fuentes."""

    OPEN_ACCESS = "OPEN_ACCESS"
    ARXIV = "ARXIV"
    UNPAYWALL = "UNPAYWALL"
    CORE = "CORE"
    CROSSREF = "CROSSREF"
    SCIHUB = "SCIHUB"
    DIRECT = "DIRECT"
    UNKNOWN = "UNKNOWN"


class HuntingLog(Base):
    """Registro de auditoría de todas las descargas.

    Cada entrada representa un intento de descarga con full trazabilidad.
    """

    __tablename__ = "hunting_log"

    # Primary Key
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Request Info
    doi: Mapped[Optional[str]] = mapped_column(String, nullable=True, index=True)
    url: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    authors: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    # Status Tracking
    status: Mapped[DownloadStatus] = mapped_column(
        SQLEnum(DownloadStatus), nullable=False, default=DownloadStatus.QUEUED, index=True
    )
    source_type: Mapped[SourceType] = mapped_column(SQLEnum(SourceType), nullable=False, default=SourceType.UNKNOWN)

    # File Info
    file_path: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    file_hash: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    file_size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Metadata
    publication_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    language: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    language_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Attempt Tracking
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    response_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Performance Metrics
    download_duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Extra Context (JSON)
    metadata_extra: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    def __repr__(self) -> str:
        return f"<HuntingLog(id={self.id}, doi={self.doi}, status={self.status}, source={self.source_type})>"


class CircuitBreakerState(Base):
    """Estado del Circuit Breaker por fuente.

    Trackea fallos consecutivos para cada mirror/source.
    """

    __tablename__ = "circuit_breaker_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_name: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)

    # Circuit State
    is_open: Mapped[bool] = mapped_column(default=False, nullable=False)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_failure_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    circuit_opened_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Stats
    total_requests: Mapped[int] = mapped_column(Integer, default=0)
    total_failures: Mapped[int] = mapped_column(Integer, default=0)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<CircuitBreakerState(source={self.source_name}, "
            f"open={self.is_open}, failures={self.consecutive_failures})>"
        )


class DailyQuota(Base):
    """Control de cuotas diarias de descarga."""

    __tablename__ = "daily_quota"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), unique=True, nullable=False)
    downloads_count: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    def __repr__(self) -> str:
        return f"<DailyQuota(date={self.date}, count={self.downloads_count})>"
