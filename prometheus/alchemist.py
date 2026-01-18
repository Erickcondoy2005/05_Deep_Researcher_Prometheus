"""
PROMETHEUS v3.0 - Module C: Alchemist (Content Processor)
OCR, validación, metadata enrichment y manifest generation
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import aiofiles
from pypdf import PdfReader

from prometheus.config import config
from prometheus.logging_config import get_logger

logger = get_logger(__name__)


class FileValidator:
    """Validador de integridad de archivos."""

    # Magic numbers para validación de tipos
    MAGIC_NUMBERS = {
        "pdf": b"%PDF",
        "epub": b"PK\x03\x04",  # ZIP-based
        "mobi": b"BOOKMOBI",
    }

    @staticmethod
    async def compute_hash(file_path: Path) -> str:
        """Calcular SHA-256 hash de un archivo.

        Args:
            file_path: Ruta al archivo

        Returns:
            Hash SHA-256 en formato hexadecimal
        """
        sha256_hash = hashlib.sha256()

        async with aiofiles.open(file_path, "rb") as f:
            while chunk := await f.read(8192):
                sha256_hash.update(chunk)

        file_hash = sha256_hash.hexdigest()
        logger.debug("file_hash_computed", file=file_path.name, hash=file_hash[:16])

        return file_hash

    @staticmethod
    async def validate_file_type(file_path: Path, expected_type: str = "pdf") -> bool:
        """Validar tipo de archivo por magic numbers.

        Args:
            file_path: Ruta al archivo
            expected_type: Tipo esperado (pdf, epub, mobi)

        Returns:
            True si el archivo coincide con el tipo esperado
        """
        if expected_type not in FileValidator.MAGIC_NUMBERS:
            logger.warning("unknown_file_type", type=expected_type)
            return False

        expected_magic = FileValidator.MAGIC_NUMBERS[expected_type]

        try:
            async with aiofiles.open(file_path, "rb") as f:
                header = await f.read(len(expected_magic))

            is_valid = header.startswith(expected_magic)

            if not is_valid:
                logger.warning("file_type_mismatch", file=file_path.name, expected=expected_type, got=header[:10].hex())

            return is_valid

        except Exception as e:
            logger.error("file_validation_error", file=file_path.name, error=str(e))
            return False

    @staticmethod
    async def is_complete_download(file_path: Path, min_size_bytes: int = 1024) -> bool:
        """Verificar que el archivo no esté truncado.

        Args:
            file_path: Ruta al archivo
            min_size_bytes: Tamaño mínimo esperado

        Returns:
            True si el archivo parece completo
        """
        try:
            size = file_path.stat().st_size

            if size < min_size_bytes:
                logger.warning("file_too_small", file=file_path.name, size=size, min=min_size_bytes)
                return False

            return True

        except Exception as e:
            logger.error("file_size_check_error", file=file_path.name, error=str(e))
            return False


class PDFProcessor:
    """Procesador de PDFs con OCR fallback."""

    def __init__(self):
        self.ocr_enabled = config.ocr_enabled

    async def extract_text(self, pdf_path: Path) -> tuple[str, bool]:
        """Extraer texto de PDF con OCR fallback.

        Args:
            pdf_path: Ruta al PDF

        Returns:
            Tupla (texto_extraído, se_usó_ocr)
        """
        try:
            # Intentar extracción normal
            text = await self._extract_text_direct(pdf_path)

            # Verificar calidad del texto
            if self._is_text_quality_acceptable(text):
                logger.info("pdf_text_extracted", file=pdf_path.name, length=len(text), ocr=False)
                return text, False

            # Si el texto es basura, intentar OCR
            if self.ocr_enabled:
                logger.info("pdf_text_quality_poor_trying_ocr", file=pdf_path.name)
                text_ocr = await self._extract_text_ocr(pdf_path)

                if text_ocr:
                    logger.info("pdf_ocr_success", file=pdf_path.name, length=len(text_ocr))
                    return text_ocr, True

            # Si todo falla, retornar lo que tenemos
            logger.warning("pdf_text_extraction_degraded", file=pdf_path.name)
            return text, False

        except Exception as e:
            logger.error("pdf_extraction_error", file=pdf_path.name, error=str(e))
            return "", False

    @staticmethod
    async def _extract_text_direct(pdf_path: Path) -> str:
        """Extracción directa de texto (método rápido)."""
        text_parts = []

        try:
            reader = PdfReader(str(pdf_path))

            for page in reader.pages:
                text_parts.append(page.extract_text())

            return "\n\n".join(text_parts)

        except Exception as e:
            logger.error("pdf_direct_extraction_error", error=str(e))
            return ""

    @staticmethod
    def _is_text_quality_acceptable(text: str, min_ratio: float = 0.7) -> bool:
        """Verificar que el texto extraído sea legible.

        Args:
            text: Texto a verificar
            min_ratio: Ratio mínimo de caracteres alfanuméricos

        Returns:
            True si la calidad es aceptable
        """
        if not text or len(text) < 100:
            return False

        # Contar caracteres alfanuméricos vs basura
        alphanum = sum(c.isalnum() or c.isspace() for c in text)
        ratio = alphanum / len(text)

        return ratio >= min_ratio

    @staticmethod
    async def _extract_text_ocr(pdf_path: Path) -> Optional[str]:
        """Extracción con OCR (pytesseract).

        Nota: Requiere Tesseract instalado en el sistema.
        """
        try:
            # TODO: Implementar OCR con pytesseract o nougat
            # Por ahora retornar None (stub)
            logger.warning("ocr_not_implemented_yet")
            return None

        except Exception as e:
            logger.error("ocr_error", error=str(e))
            return None

    async def extract_metadata(self, pdf_path: Path) -> Dict[str, Any]:
        """Extraer metadata del PDF.

        Args:
            pdf_path: Ruta al PDF

        Returns:
            Dict con metadata extraída
        """
        metadata = {
            "title": None,
            "author": None,
            "subject": None,
            "creator": None,
            "producer": None,
            "creation_date": None,
            "modification_date": None,
            "page_count": 0,
        }

        try:
            reader = PdfReader(str(pdf_path))
            meta = reader.metadata

            if meta:
                metadata["title"] = meta.get("/Title")
                metadata["author"] = meta.get("/Author")
                metadata["subject"] = meta.get("/Subject")
                metadata["creator"] = meta.get("/Creator")
                metadata["producer"] = meta.get("/Producer")
                metadata["creation_date"] = meta.get("/CreationDate")
                metadata["modification_date"] = meta.get("/ModDate")

            metadata["page_count"] = len(reader.pages)

            logger.debug("pdf_metadata_extracted", file=pdf_path.name, pages=metadata["page_count"])

        except Exception as e:
            logger.error("pdf_metadata_error", file=pdf_path.name, error=str(e))

        return metadata


class MetadataEnricher:
    """Enriquecedor de metadata usando APIs externas."""

    @staticmethod
    async def enrich_from_doi(doi: str) -> Dict[str, Any]:
        """Obtener metadata completa desde DOI usando CrossRef.

        Args:
            doi: DOI del paper

        Returns:
            Dict con metadata enriquecida
        """
        if not doi or not config.enable_metadata_enrichment:
            return {}

        try:
            import httpx

            url = f"https://api.crossref.org/works/{doi}"
            headers = {}

            if config.crossref_api_email:
                headers["User-Agent"] = f"PrometheusBot/3.0 (mailto:{config.crossref_api_email})"

            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(url, headers=headers)
                response.raise_for_status()

                data = response.json()
                message = data.get("message", {})

                enriched = {
                    "title": message.get("title", [""])[0] if isinstance(message.get("title"), list) else "",
                    "authors": [],
                    "abstract": message.get("abstract", ""),
                    "published_date": None,
                    "journal": message.get("container-title", [""])[0]
                    if isinstance(message.get("container-title"), list)
                    else "",
                    "volume": message.get("volume", ""),
                    "issue": message.get("issue", ""),
                    "pages": message.get("page", ""),
                    "issn": message.get("ISSN", []),
                    "doi": doi,
                    "url": message.get("URL", f"https://doi.org/{doi}"),
                }

                # Extraer autores
                for author in message.get("author", []):
                    given = author.get("given", "")
                    family = author.get("family", "")
                    if given or family:
                        enriched["authors"].append(f"{given} {family}".strip())

                # Fecha de publicación
                date_parts = message.get("published-print", {}).get("date-parts")
                if not date_parts:
                    date_parts = message.get("published-online", {}).get("date-parts")

                if date_parts and len(date_parts) > 0:
                    parts = date_parts[0]
                    year = parts[0] if len(parts) > 0 else 2024
                    month = parts[1] if len(parts) > 1 else 1
                    day = parts[2] if len(parts) > 2 else 1

                    try:
                        enriched["published_date"] = datetime(year, month, day, tzinfo=timezone.utc).isoformat()
                    except ValueError:
                        pass

                logger.info("metadata_enriched_from_doi", doi=doi)
                return enriched

        except Exception as e:
            logger.error("metadata_enrichment_failed", doi=doi, error=str(e))
            return {}


class ManifestGenerator:
    """Generador de manifests de auditoría."""

    @staticmethod
    async def generate_manifest(
        file_path: Path,
        url: str,
        status: str,
        file_hash: str,
        source_type: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Path:
        """Generar manifest JSON de auditoría.

        Args:
            file_path: Ruta al archivo descargado
            url: URL de origen
            status: Estado de la descarga
            file_hash: Hash SHA-256 del archivo
            source_type: Tipo de fuente
            metadata: Metadata adicional

        Returns:
            Ruta al archivo manifest generado
        """
        manifest = {
            "file_name": file_path.name,
            "file_path": str(file_path),
            "file_hash": file_hash,
            "file_size_bytes": file_path.stat().st_size,
            "url": url,
            "status": status,
            "source_type": source_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "metadata": metadata or {},
        }

        manifest_path = file_path.with_suffix(file_path.suffix + ".manifest.json")

        async with aiofiles.open(manifest_path, "w", encoding="utf-8") as f:
            await f.write(json.dumps(manifest, indent=2, ensure_ascii=False))

        logger.info("manifest_generated", file=file_path.name, manifest=manifest_path.name)

        return manifest_path


class Alchemist:
    """Orquestador de procesamiento de contenido."""

    def __init__(self):
        self.validator = FileValidator()
        self.pdf_processor = PDFProcessor()
        self.enricher = MetadataEnricher()
        self.manifest_gen = ManifestGenerator()

    async def process_download(
        self, file_path: Path, url: str, doi: Optional[str] = None, source_type: str = "UNKNOWN"
    ) -> Dict[str, Any]:
        """Pipeline completo de procesamiento.

        Args:
            file_path: Ruta al archivo descargado
            url: URL de origen
            doi: DOI del paper (opcional)
            source_type: Tipo de fuente

        Returns:
            Dict con resultado del procesamiento
        """
        result = {
            "file_path": str(file_path),
            "status": "PROCESSING",
            "validation": {"file_type": False, "complete": False, "hash": None},
            "text_extraction": {"success": False, "length": 0, "used_ocr": False},
            "metadata": {},
            "manifest_path": None,
        }

        try:
            # 1. Validación de archivo
            logger.info("processing_file", file=file_path.name, step="validation")

            is_complete = await self.validator.is_complete_download(file_path)
            is_valid_type = await self.validator.validate_file_type(file_path, "pdf")
            file_hash = await self.validator.compute_hash(file_path)

            result["validation"]["complete"] = is_complete
            result["validation"]["file_type"] = is_valid_type
            result["validation"]["hash"] = file_hash

            if not (is_complete and is_valid_type):
                result["status"] = "VALIDATION_FAILED"
                logger.warning("file_validation_failed", file=file_path.name)
                return result

            # 2. Extracción de texto
            logger.info("processing_file", file=file_path.name, step="text_extraction")

            text, used_ocr = await self.pdf_processor.extract_text(file_path)
            result["text_extraction"]["success"] = bool(text)
            result["text_extraction"]["length"] = len(text)
            result["text_extraction"]["used_ocr"] = used_ocr

            # 3. Extracción de metadata del PDF
            logger.info("processing_file", file=file_path.name, step="metadata_extraction")

            pdf_metadata = await self.pdf_processor.extract_metadata(file_path)
            result["metadata"]["pdf"] = pdf_metadata

            # 4. Enriquecimiento de metadata (si hay DOI)
            if doi:
                logger.info("processing_file", file=file_path.name, step="metadata_enrichment")
                enriched = await self.enricher.enrich_from_doi(doi)
                result["metadata"]["enriched"] = enriched

            # 5. Generar manifest
            logger.info("processing_file", file=file_path.name, step="manifest_generation")

            manifest_path = await self.manifest_gen.generate_manifest(
                file_path=file_path,
                url=url,
                status="SUCCESS",
                file_hash=file_hash,
                source_type=source_type,
                metadata=result["metadata"],
            )

            result["manifest_path"] = str(manifest_path)
            result["status"] = "SUCCESS"

            logger.info("file_processing_complete", file=file_path.name, status="SUCCESS")

        except Exception as e:
            logger.error("file_processing_error", file=file_path.name, error=str(e))
            result["status"] = "ERROR"
            result["error"] = str(e)

        return result
