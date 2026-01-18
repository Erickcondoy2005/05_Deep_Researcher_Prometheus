"""
PROMETHEUS v3.0 - Async Database Manager
Gestión asíncrona de SQLite con context managers
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from prometheus.config import config
from prometheus.logging_config import get_logger
from prometheus.models import (
    Base,
    CircuitBreakerState,
    DailyQuota,
    DownloadStatus,
    HuntingLog,
)

logger = get_logger(__name__)


class DatabaseManager:
    """Manager asíncrono para todas las operaciones de base de datos."""

    def __init__(self, db_path: Optional[Path] = None):
        """Inicializar database manager.

        Args:
            db_path: Ruta a la base de datos SQLite (default: desde config)
        """
        self.db_path = db_path or config.hunting_log_db
        self.engine: Optional[AsyncEngine] = None
        self.session_maker: Optional[async_sessionmaker[AsyncSession]] = None

    async def initialize(self) -> None:
        """Crear engine y tablas si no existen."""
        # Asegurar que el directorio existe
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # Crear engine async
        db_url = f"sqlite+aiosqlite:///{self.db_path}"
        self.engine = create_async_engine(
            db_url,
            echo=False,  # True para debug SQL
            future=True,
        )

        # Crear session maker
        self.session_maker = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        # Crear tablas
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        logger.info("database_initialized", db_path=str(self.db_path))

    async def close(self) -> None:
        """Cerrar conexiones."""
        if self.engine:
            await self.engine.dispose()
            logger.info("database_closed")

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Context manager para sesiones.

        Yields:
            AsyncSession configurada con auto-rollback en errores
        """
        if not self.session_maker:
            raise RuntimeError("Database no inicializada. Llama a initialize() primero.")

        async with self.session_maker() as session:
            try:
                yield session
                await session.commit()
            except SQLAlchemyError as e:
                await session.rollback()
                logger.error("database_error", error=str(e))
                raise

    # === HUNTING LOG OPERATIONS ===

    async def create_hunt_log(
        self, url: str, doi: Optional[str] = None, title: Optional[str] = None, **kwargs
    ) -> HuntingLog:
        """Crear nueva entrada en hunting log.

        Args:
            url: URL del recurso
            doi: DOI si existe
            title: Título del paper
            **kwargs: Campos adicionales

        Returns:
            Entrada creada con ID asignado
        """
        async with self.session() as session:
            log_entry = HuntingLog(url=url, doi=doi, title=title, status=DownloadStatus.QUEUED, **kwargs)
            session.add(log_entry)
            await session.flush()
            await session.refresh(log_entry)

            logger.info("hunt_log_created", log_id=log_entry.id, url=url, doi=doi)
            return log_entry

    async def update_hunt_log(self, log_id: int, **updates) -> None:
        """Actualizar entrada existente.

        Args:
            log_id: ID de la entrada
            **updates: Campos a actualizar
        """
        async with self.session() as session:
            await session.execute(
                update(HuntingLog)
                .where(HuntingLog.id == log_id)
                .values(**updates, updated_at=datetime.now(timezone.utc))
            )

            logger.debug("hunt_log_updated", log_id=log_id, fields=list(updates.keys()))

    async def get_hunt_log(self, log_id: int) -> Optional[HuntingLog]:
        """Obtener entrada por ID."""
        async with self.session() as session:
            result = await session.execute(select(HuntingLog).where(HuntingLog.id == log_id))
            return result.scalar_one_or_none()

    async def get_logs_by_status(self, status: DownloadStatus, limit: int = 100) -> List[HuntingLog]:
        """Obtener logs por estado."""
        async with self.session() as session:
            result = await session.execute(
                select(HuntingLog)
                .where(HuntingLog.status == status)
                .order_by(HuntingLog.created_at.desc())
                .limit(limit)
            )
            return list(result.scalars().all())

    # === CIRCUIT BREAKER OPERATIONS ===

    async def get_circuit_state(self, source_name: str) -> Optional[CircuitBreakerState]:
        """Obtener estado del circuit breaker."""
        async with self.session() as session:
            result = await session.execute(
                select(CircuitBreakerState).where(CircuitBreakerState.source_name == source_name)
            )
            return result.scalar_one_or_none()

    async def record_circuit_success(self, source_name: str) -> None:
        """Registrar éxito (resetear failures)."""
        async with self.session() as session:
            state = await self._get_or_create_circuit(session, source_name)
            state.consecutive_failures = 0
            state.is_open = False
            state.total_requests += 1
            state.updated_at = datetime.now(timezone.utc)

            logger.debug("circuit_success", source=source_name)

    async def record_circuit_failure(self, source_name: str) -> bool:
        """Registrar fallo. Retorna True si el circuit debe abrirse."""
        async with self.session() as session:
            state = await self._get_or_create_circuit(session, source_name)
            state.consecutive_failures += 1
            state.total_failures += 1
            state.total_requests += 1
            state.last_failure_at = datetime.now(timezone.utc)

            # Verificar si debe abrirse el circuit
            if state.consecutive_failures >= config.circuit_breaker_failure_threshold:
                if not state.is_open:
                    state.is_open = True
                    state.circuit_opened_at = datetime.now(timezone.utc)
                    logger.warning("circuit_breaker_opened", source=source_name, failures=state.consecutive_failures)
                return True

            return False

    async def check_circuit_timeout(self, source_name: str) -> bool:
        """Verificar si el circuit breaker puede cerrarse por timeout."""
        state = await self.get_circuit_state(source_name)
        if not state or not state.is_open:
            return False

        timeout_delta = timedelta(seconds=config.circuit_breaker_timeout_seconds)
        if state.circuit_opened_at and (datetime.now(timezone.utc) - state.circuit_opened_at > timeout_delta):
            async with self.session() as session:
                state.is_open = False
                state.consecutive_failures = 0
                session.add(state)

                logger.info("circuit_breaker_closed", source=source_name, reason="timeout")
                return True

        return False

    async def _get_or_create_circuit(self, session: AsyncSession, source_name: str) -> CircuitBreakerState:
        """Helper: Obtener o crear estado de circuit breaker."""
        result = await session.execute(
            select(CircuitBreakerState).where(CircuitBreakerState.source_name == source_name)
        )
        state = result.scalar_one_or_none()

        if not state:
            state = CircuitBreakerState(source_name=source_name)
            session.add(state)
            await session.flush()

        return state

    # === QUOTA OPERATIONS ===

    async def get_today_quota(self) -> DailyQuota:
        """Obtener cuota del día actual."""
        today = datetime.now(timezone.utc).date()

        async with self.session() as session:
            result = await session.execute(select(DailyQuota).where(func.date(DailyQuota.date) == today))
            quota = result.scalar_one_or_none()

            if not quota:
                quota = DailyQuota(date=datetime.combine(today, datetime.min.time()).replace(tzinfo=timezone.utc))
                session.add(quota)
                await session.flush()
                await session.refresh(quota)

            return quota

    async def increment_daily_quota(self) -> bool:
        """Incrementar contador diario. Retorna False si se excedió el límite."""
        quota = await self.get_today_quota()

        if quota.downloads_count >= config.max_downloads_per_day:
            logger.warning("daily_quota_exceeded", current=quota.downloads_count, limit=config.max_downloads_per_day)
            return False

        async with self.session() as session:
            await session.execute(
                update(DailyQuota)
                .where(DailyQuota.id == quota.id)
                .values(downloads_count=DailyQuota.downloads_count + 1, updated_at=datetime.now(timezone.utc))
            )

        logger.debug("quota_incremented", count=quota.downloads_count + 1, limit=config.max_downloads_per_day)
        return True

    async def count_downloads_today(self) -> int:
        """Contar descargas exitosas de hoy."""
        quota = await self.get_today_quota()
        return quota.downloads_count

    async def update_hunt_status_by_hash(
        self, file_hash: str, status: DownloadStatus, file_path: Optional[str] = None
    ) -> None:
        """Actualizar status por file hash."""
        async with self.session() as session:
            updates = {"status": status, "updated_at": datetime.now(timezone.utc)}
            if file_path:
                updates["file_path"] = file_path

            await session.execute(update(HuntingLog).where(HuntingLog.file_hash == file_hash).values(**updates))

            logger.debug("hunt_log_updated_by_hash", hash=file_hash[:16], status=status)

    # === STATS & MONITORING ===

    async def get_stats(self) -> dict:
        """Obtener estadísticas generales."""
        async with self.session() as session:
            # Count by status
            status_counts = await session.execute(
                select(HuntingLog.status, func.count(HuntingLog.id)).group_by(HuntingLog.status)
            )

            # Success rate
            total = await session.execute(select(func.count(HuntingLog.id)))
            success = await session.execute(
                select(func.count(HuntingLog.id)).where(HuntingLog.status == DownloadStatus.SUCCESS)
            )

            total_count = total.scalar() or 0
            success_count = success.scalar() or 0
            success_rate = (success_count / total_count * 100) if total_count > 0 else 0

            # Today's quota
            quota = await self.get_today_quota()

            return {
                "total_downloads": total_count,
                "success_count": success_count,
                "success_rate": round(success_rate, 2),
                "status_breakdown": dict(status_counts.all()),
                "today_quota_used": quota.downloads_count,
                "today_quota_limit": config.max_downloads_per_day,
            }


# Singleton global
db_manager = DatabaseManager()
