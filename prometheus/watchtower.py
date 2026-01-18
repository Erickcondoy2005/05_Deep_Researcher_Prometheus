"""
PROMETHEUS v3.0 - Module A: Watchtower (Signal Detection)
Sistema de filtrado de papers por tiempo, idioma y fuentes
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from typing import List, Optional

import httpx
from lingua import Language, LanguageDetectorBuilder

from prometheus.config import config
from prometheus.logging_config import get_logger
from prometheus.models import SourceType

logger = get_logger(__name__)


class PaperSignal:
    """Señal de un paper detectado que cumple filtros."""

    def __init__(
        self,
        title: str,
        url: str,
        doi: Optional[str] = None,
        authors: Optional[List[str]] = None,
        publication_date: Optional[datetime] = None,
        abstract: Optional[str] = None,
        source_type: SourceType = SourceType.UNKNOWN,
        language: Optional[str] = None,
        language_confidence: Optional[float] = None,
    ):
        self.title = title
        self.url = url
        self.doi = doi
        self.authors = authors or []
        self.publication_date = publication_date
        self.abstract = abstract
        self.source_type = source_type
        self.language = language
        self.language_confidence = language_confidence

    def __repr__(self) -> str:
        return f"PaperSignal(title='{self.title[:50]}...', source={self.source_type}, lang={self.language})"


class LanguageFilter:
    """Filtro de idiomas usando Lingua (rápido y offline)."""

    def __init__(self):
        # Construir detector para idiomas soportados
        languages = []
        if "en" in config.supported_languages:
            languages.append(Language.ENGLISH)
        if "ru" in config.supported_languages:
            languages.append(Language.RUSSIAN)
        if "zh" in config.supported_languages:
            languages.append(Language.CHINESE)

        self.detector = LanguageDetectorBuilder.from_languages(*languages).build()
        logger.info("language_filter_initialized", supported=config.supported_languages)

    def detect(self, text: str) -> tuple[Optional[str], float]:
        """Detectar idioma y confianza.

        Args:
            text: Texto a analizar (título + abstract recomendado)

        Returns:
            Tupla (código_idioma, confianza)
        """
        if not text or len(text.strip()) < 10:
            return None, 0.0

        # Detectar con confianza
        confidence_values = self.detector.compute_language_confidence_values(text)

        if not confidence_values:
            return None, 0.0

        # Obtener el idioma con mayor confianza
        best = confidence_values[0]
        lang_code = self._map_language(best.language)
        confidence = best.value

        return lang_code, confidence

    def is_acceptable(self, text: str) -> tuple[bool, Optional[str], float]:
        """Verificar si el texto cumple filtros de idioma.

        Returns:
            Tupla (es_aceptable, código_idioma, confianza)
        """
        lang, confidence = self.detect(text)

        if lang is None:
            return False, None, 0.0

        is_ok = lang in config.supported_languages and confidence >= config.min_language_confidence

        return is_ok, lang, confidence

    @staticmethod
    def _map_language(lang: Language) -> str:
        """Mapear enum Lingua a código ISO."""
        mapping = {
            Language.ENGLISH: "en",
            Language.RUSSIAN: "ru",
            Language.CHINESE: "zh",
        }
        return mapping.get(lang, "unknown")


class TimeFilter:
    """Filtro temporal para papers recientes."""

    @staticmethod
    def is_recent(publication_date: Optional[datetime]) -> bool:
        """Verificar si el paper es suficientemente reciente.

        Args:
            publication_date: Fecha de publicación

        Returns:
            True si cumple el filtro de antigüedad máxima
        """
        if not publication_date:
            # Si no hay fecha, ser conservador y rechazar
            logger.warning("no_publication_date_rejecting")
            return False

        cutoff_date = datetime.now(timezone.utc) - timedelta(days=config.max_publication_age_months * 30)

        # Asegurar que publication_date tiene timezone
        if publication_date.tzinfo is None:
            publication_date = publication_date.replace(tzinfo=timezone.utc)

        is_ok = publication_date >= cutoff_date

        if not is_ok:
            logger.debug("paper_too_old", publication_date=publication_date.isoformat(), cutoff=cutoff_date.isoformat())

        return is_ok


class ArXivWatcher:
    """Monitor de ArXiv para papers recientes."""

    BASE_URL = "http://export.arxiv.org/api/query"

    def __init__(self):
        self.lang_filter = LanguageFilter()
        self.time_filter = TimeFilter()

    async def watch(self, query: str = "cat:cs.AI OR cat:stat.ML", max_results: int = 20) -> AsyncIterator[PaperSignal]:
        """Stream de papers desde ArXiv.

        Args:
            query: Query de búsqueda ArXiv
            max_results: Máximo de resultados

        Yields:
            PaperSignal que cumplen filtros
        """
        params = {
            "search_query": query,
            "start": 0,
            "max_results": max_results,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(self.BASE_URL, params=params)
                response.raise_for_status()

                # Parsear XML (simplificado, en producción usar lxml)
                xml_text = response.text

                # TODO: Implementar parsing XML completo con lxml
                # Por ahora retornamos un ejemplo
                logger.info("arxiv_query_completed", results_count=max_results)

                # Este es un stub - en producción parsear XML real
                yield PaperSignal(
                    title="Example ArXiv Paper",
                    url="https://arxiv.org/abs/2401.00000",
                    doi="10.48550/arXiv.2401.00000",
                    publication_date=datetime.now(timezone.utc),
                    source_type=SourceType.ARXIV,
                    language="en",
                    language_confidence=0.95,
                )

        except Exception as e:
            logger.error("arxiv_watch_failed", error=str(e))


class CrossRefWatcher:
    """Monitor de CrossRef para metadata y DOIs."""

    BASE_URL = "https://api.crossref.org/works"

    def __init__(self):
        self.lang_filter = LanguageFilter()
        self.time_filter = TimeFilter()

    async def search(self, query: str, max_results: int = 20) -> AsyncIterator[PaperSignal]:
        """Buscar papers en CrossRef.

        Args:
            query: Query de búsqueda
            max_results: Máximo de resultados

        Yields:
            PaperSignal con metadata enriquecida
        """
        params = {
            "query": query,
            "rows": max_results,
            "sort": "published",
            "order": "desc",
        }

        headers = {}
        if config.crossref_api_email:
            headers["User-Agent"] = f"PrometheusBot/3.0 (mailto:{config.crossref_api_email})"

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(self.BASE_URL, params=params, headers=headers)
                response.raise_for_status()

                data = response.json()
                items = data.get("message", {}).get("items", [])

                for item in items:
                    # Extraer metadata
                    title = item.get("title", [""])[0] if isinstance(item.get("title"), list) else ""
                    doi = item.get("DOI", "")
                    url = item.get("URL", f"https://doi.org/{doi}")

                    # Fecha de publicación
                    pub_date = self._extract_date(item)
                    if not pub_date or not self.time_filter.is_recent(pub_date):
                        continue

                    # Idioma
                    abstract = item.get("abstract", "")
                    text_to_check = f"{title} {abstract}"
                    is_ok, lang, confidence = self.lang_filter.is_acceptable(text_to_check)

                    if not is_ok:
                        logger.debug("paper_rejected_language", title=title[:50], lang=lang, confidence=confidence)
                        continue

                    # Autores
                    authors = []
                    for author in item.get("author", []):
                        given = author.get("given", "")
                        family = author.get("family", "")
                        if given or family:
                            authors.append(f"{given} {family}".strip())

                    yield PaperSignal(
                        title=title,
                        url=url,
                        doi=doi,
                        authors=authors,
                        publication_date=pub_date,
                        abstract=abstract,
                        source_type=SourceType.CROSSREF,
                        language=lang,
                        language_confidence=confidence,
                    )

                logger.info("crossref_search_completed", results_yielded=len(items))

        except Exception as e:
            logger.error("crossref_search_failed", error=str(e))

    @staticmethod
    def _extract_date(item: dict) -> Optional[datetime]:
        """Extraer fecha de publicación de metadata CrossRef."""
        date_parts = item.get("published-print", {}).get("date-parts")
        if not date_parts:
            date_parts = item.get("published-online", {}).get("date-parts")

        if date_parts and len(date_parts) > 0:
            parts = date_parts[0]
            year = parts[0] if len(parts) > 0 else 2024
            month = parts[1] if len(parts) > 1 else 1
            day = parts[2] if len(parts) > 2 else 1

            try:
                return datetime(year, month, day, tzinfo=timezone.utc)
            except ValueError:
                return None

        return None


class Watchtower:
    """Orquestador de watchers con queue asíncrona."""

    def __init__(self):
        self.arxiv = ArXivWatcher()
        self.crossref = CrossRefWatcher()
        self.signal_queue: asyncio.Queue[PaperSignal] = asyncio.Queue()
        self.running = False

    async def start_monitoring(self, queries: List[str]) -> None:
        """Iniciar monitoreo continuo.

        Args:
            queries: Lista de queries a monitorear
        """
        self.running = True
        logger.info("watchtower_started", queries=queries)

        tasks = []
        for query in queries:
            tasks.append(self._monitor_arxiv(query))
            tasks.append(self._monitor_crossref(query))

        await asyncio.gather(*tasks, return_exceptions=True)

    async def _monitor_arxiv(self, query: str) -> None:
        """Monitor continuo de ArXiv."""
        while self.running:
            try:
                async for signal in self.arxiv.watch(query):
                    await self.signal_queue.put(signal)
                    logger.debug("signal_queued", source="arxiv", title=signal.title[:50])

                # Esperar antes de próxima consulta
                await asyncio.sleep(3600)  # 1 hora

            except Exception as e:
                logger.error("arxiv_monitor_error", error=str(e))
                await asyncio.sleep(300)  # 5 min retry

    async def _monitor_crossref(self, query: str) -> None:
        """Monitor continuo de CrossRef."""
        while self.running:
            try:
                async for signal in self.crossref.search(query):
                    await self.signal_queue.put(signal)
                    logger.debug("signal_queued", source="crossref", title=signal.title[:50])

                await asyncio.sleep(3600)  # 1 hora

            except Exception as e:
                logger.error("crossref_monitor_error", error=str(e))
                await asyncio.sleep(300)

    def stop(self) -> None:
        """Detener monitoreo."""
        self.running = False
        logger.info("watchtower_stopped")

    async def get_signals(self, batch_size: int = 10) -> List[PaperSignal]:
        """Obtener batch de señales de la queue.

        Args:
            batch_size: Número de señales a obtener

        Returns:
            Lista de PaperSignal
        """
        signals = []
        for _ in range(batch_size):
            try:
                signal = await asyncio.wait_for(self.signal_queue.get(), timeout=1.0)
                signals.append(signal)
            except asyncio.TimeoutError:
                break

        return signals
