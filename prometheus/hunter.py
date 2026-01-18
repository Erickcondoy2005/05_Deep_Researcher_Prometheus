"""
PROMETHEUS v3.0 - Module B: Hunter (Retrieval Engine)
Sistema de descarga resiliente con circuit breaker y stealth ops
"""

import asyncio
import hashlib
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urljoin, urlparse

import aiofiles
import aiohttp
from fake_useragent import UserAgent
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from prometheus.config import config
from prometheus.database import db_manager
from prometheus.logging_config import get_logger
from prometheus.models import DownloadStatus, SourceType

logger = get_logger(__name__)


class DownloadTarget:
    """Modelo de un target de descarga."""

    def __init__(
        self,
        url: str,
        doi: Optional[str] = None,
        title: Optional[str] = None,
        source_type: SourceType = SourceType.UNKNOWN,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        self.url = url
        self.doi = doi
        self.title = title
        self.source_type = source_type
        self.metadata = metadata or {}


class StealthSession:
    """Sesión HTTP con capacidades de stealth.

    Features:
    - User-Agent rotation
    - Jitter delays
    - Human-like headers
    """

    def __init__(self):
        self.ua = UserAgent()
        self._session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self):
        timeout = aiohttp.ClientTimeout(total=60, connect=10)
        self._session = aiohttp.ClientSession(timeout=timeout)
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._session:
            await self._session.close()

    def _get_headers(self) -> Dict[str, str]:
        """Generar headers con rotación de User-Agent."""
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate, br",
            "DNT": "1",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }

        if config.user_agent_rotation:
            headers["User-Agent"] = self.ua.random
        else:
            headers["User-Agent"] = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )

        return headers

    async def _apply_jitter(self) -> None:
        """Aplicar delay con jitter para simular comportamiento humano."""
        if not config.jitter_enabled:
            return

        delay = random.uniform(config.min_delay_seconds, config.max_delay_seconds)
        await asyncio.sleep(delay)

    async def get(self, url: str, allow_redirects: bool = True, **kwargs) -> aiohttp.ClientResponse:
        """GET request con stealth."""
        if not self._session:
            raise RuntimeError("Session no iniciada. Usa async with.")

        await self._apply_jitter()

        headers = self._get_headers()
        headers.update(kwargs.pop("headers", {}))

        return await self._session.get(url, headers=headers, allow_redirects=allow_redirects, **kwargs)


class Hunter:
    """Motor de descarga con priorización y circuit breaker.

    Strategy:
    1. Intentar fuentes Open Access (arxiv, unpaywall, core)
    2. Si falla, intentar Sci-Hub (solo si está habilitado)
    3. Circuit breaker bloquea fuentes con fallos consecutivos
    4. Exponential backoff en reintentos
    """

    def __init__(self):
        self.download_semaphore = asyncio.Semaphore(config.max_concurrent_downloads)

    async def hunt(self, target: DownloadTarget) -> Optional[Path]:
        """Intentar descargar un target siguiendo la estrategia de priorización.

        Args:
            target: Target de descarga

        Returns:
            Path al archivo descargado o None si falla
        """
        # Verificar quota diaria
        if not await db_manager.increment_daily_quota():
            logger.warning("download_skipped_quota", url=target.url, reason="daily_quota_exceeded")
            return None

        # Crear entrada en hunting log
        log_entry = await db_manager.create_hunt_log(
            url=target.url,
            doi=target.doi,
            title=target.title,
            source_type=target.source_type,
            metadata_extra=target.metadata,
        )

        async with self.download_semaphore:
            try:
                # Actualizar status a IN_PROGRESS
                await db_manager.update_hunt_log(log_entry.id, status=DownloadStatus.IN_PROGRESS)

                # Intentar descarga
                file_path = await self._attempt_download(target, log_entry.id)

                if file_path:
                    # Calcular hash
                    file_hash = await self._calculate_hash(file_path)
                    file_size = file_path.stat().st_size

                    # Actualizar log con éxito
                    await db_manager.update_hunt_log(
                        log_entry.id,
                        status=DownloadStatus.SUCCESS,
                        file_path=str(file_path),
                        file_hash=file_hash,
                        file_size_bytes=file_size,
                        completed_at=datetime.now(timezone.utc),
                    )

                    logger.info(
                        "download_success",
                        log_id=log_entry.id,
                        url=target.url,
                        file_path=str(file_path),
                        size_mb=round(file_size / 1024 / 1024, 2),
                    )

                    return file_path
                else:
                    # Falló
                    await db_manager.update_hunt_log(
                        log_entry.id,
                        status=DownloadStatus.FAILED,
                        completed_at=datetime.now(timezone.utc),
                    )
                    return None

            except Exception as e:
                logger.error(
                    "download_exception",
                    log_id=log_entry.id,
                    url=target.url,
                    error=str(e),
                    exc_info=True,
                )

                await db_manager.update_hunt_log(
                    log_entry.id,
                    status=DownloadStatus.FAILED,
                    last_error=str(e),
                    completed_at=datetime.now(timezone.utc),
                )
                return None

    async def _attempt_download(self, target: DownloadTarget, log_id: int) -> Optional[Path]:
        """Intentar descarga con strategy de priorización."""

        # Strategy 1: Open Access sources (priority)
        for source in config.priority_sources:
            if await self._is_circuit_open(source):
                logger.debug("circuit_breaker_skip", source=source, url=target.url)
                continue

            try:
                file_path = await self._download_from_source(source=source, target=target, log_id=log_id)

                if file_path:
                    await db_manager.record_circuit_success(source)
                    return file_path

            except Exception as e:
                logger.warning("source_attempt_failed", source=source, url=target.url, error=str(e))

                # Registrar fallo en circuit breaker
                circuit_opened = await db_manager.record_circuit_failure(source)
                if circuit_opened:
                    await db_manager.update_hunt_log(log_id, status=DownloadStatus.CIRCUIT_OPEN)

        # Strategy 2: Sci-Hub fallback (solo si está habilitado)
        if config.scihub_enabled and target.doi:
            for mirror in config.scihub_mirrors:
                if await self._is_circuit_open(mirror):
                    continue

                try:
                    file_path = await self._download_from_scihub(mirror=mirror, doi=target.doi, log_id=log_id)

                    if file_path:
                        await db_manager.record_circuit_success(mirror)
                        return file_path

                except Exception as e:
                    logger.warning("scihub_attempt_failed", mirror=mirror, doi=target.doi, error=str(e))
                    await db_manager.record_circuit_failure(mirror)

        # Todas las strategies fallaron
        return None

    async def _download_from_source(self, source: str, target: DownloadTarget, log_id: int) -> Optional[Path]:
        """Descargar desde una fuente específica.

        TODO: Implementar lógica específica por fuente (arxiv, unpaywall, core)
        Por ahora, intenta download directo.
        """
        return await self._download_direct(target.url, log_id)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=16),
        retry=retry_if_exception_type((aiohttp.ClientError, asyncio.TimeoutError)),
    )
    async def _download_direct(self, url: str, log_id: int) -> Optional[Path]:
        """Download directo con retry exponential backoff."""
        async with StealthSession() as session:
            async with session.get(url) as response:
                if response.status != 200:
                    logger.warning("download_failed_status", url=url, status=response.status)

                    await db_manager.update_hunt_log(
                        log_id, response_code=response.status, attempts=db_manager.get_hunt_log(log_id).attempts + 1
                    )
                    return None

                # Generar filename
                filename = self._generate_filename(url)
                file_path = config.incoming_dir / filename

                # Download con streaming
                async with aiofiles.open(file_path, mode="wb") as f:
                    async for chunk in response.content.iter_chunked(8192):
                        await f.write(chunk)

                logger.debug("file_downloaded", url=url, file_path=str(file_path))

                return file_path

    async def _download_from_scihub(self, mirror: str, doi: str, log_id: int) -> Optional[Path]:
        """Download desde Sci-Hub mirror."""
        scihub_url = urljoin(mirror, doi)

        logger.debug("attempting_scihub", mirror=mirror, doi=doi, url=scihub_url)

        # TODO: Implementar lógica específica de Sci-Hub
        # (parsing de página, extracción de PDF link, etc.)
        return await self._download_direct(scihub_url, log_id)

    async def _is_circuit_open(self, source: str) -> bool:
        """Verificar si el circuit breaker está abierto."""
        # Primero verificar si puede cerrarse por timeout
        await db_manager.check_circuit_timeout(source)

        # Obtener estado actual
        state = await db_manager.get_circuit_state(source)
        return state.is_open if state else False

    def _generate_filename(self, url: str) -> str:
        """Generar filename único basado en URL."""
        parsed = urlparse(url)
        base_name = Path(parsed.path).name or "document"

        # Añadir timestamp para unicidad
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Asegurar extensión .pdf
        if not base_name.endswith(".pdf"):
            base_name = f"{base_name}.pdf"

        return f"{timestamp}_{base_name}"

    async def _calculate_hash(self, file_path: Path) -> str:
        """Calcular SHA256 hash de un archivo."""
        sha256_hash = hashlib.sha256()

        async with aiofiles.open(file_path, mode="rb") as f:
            while chunk := await f.read(8192):
                sha256_hash.update(chunk)

        return f"sha256:{sha256_hash.hexdigest()}"


# Singleton global
hunter = Hunter()
