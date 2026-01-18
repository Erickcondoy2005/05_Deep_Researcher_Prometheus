"""
PROMETHEUS v3.0 - Module D: Gatekeeper (Sandbox & Integration)
Sistema de cuarentena, validación de seguridad y sincronización con RAG
"""

import asyncio
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional

from prometheus.alchemist import Alchemist, FileValidator
from prometheus.config import config
from prometheus.database import DatabaseManager
from prometheus.logging_config import get_logger
from prometheus.models import DownloadStatus

logger = get_logger(__name__)


class QuotaManager:
    """Gestor de cuotas diarias de descargas."""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self.max_per_day = config.max_downloads_per_day

    async def check_quota(self) -> tuple[bool, int, int]:
        """Verificar si hay cuota disponible para hoy.

        Returns:
            Tupla (tiene_cuota, usados_hoy, límite)
        """
        today_count = await self.db.count_downloads_today()
        has_quota = today_count < self.max_per_day

        logger.debug("quota_check", used=today_count, limit=self.max_per_day, available=has_quota)

        return has_quota, today_count, self.max_per_day

    async def wait_for_quota(self) -> None:
        """Esperar hasta que haya cuota disponible.

        Bloquea hasta el siguiente día si se alcanzó el límite.
        """
        has_quota, used, limit = await self.check_quota()

        if has_quota:
            return

        # Calcular tiempo hasta medianoche UTC
        now = datetime.now(timezone.utc)
        tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        wait_seconds = (tomorrow - now).total_seconds()

        logger.warning("quota_exceeded_waiting", used=used, limit=limit, wait_hours=wait_seconds / 3600)

        await asyncio.sleep(wait_seconds)


class SandboxValidator:
    """Validador de seguridad para archivos en cuarentena."""

    def __init__(self):
        self.file_validator = FileValidator()

    async def validate_file(self, file_path: Path) -> Dict[str, any]:
        """Validación completa de seguridad de un archivo.

        Args:
            file_path: Ruta al archivo en sandbox

        Returns:
            Dict con resultado de validación
        """
        result = {
            "path": str(file_path),
            "safe": False,
            "checks": {
                "exists": False,
                "size_ok": False,
                "type_valid": False,
                "hash_computed": False,
                "permissions_ok": False,
            },
            "hash": None,
            "size": 0,
            "warnings": [],
        }

        try:
            # 1. Verificar existencia
            if not file_path.exists():
                result["warnings"].append("file_not_found")
                return result

            result["checks"]["exists"] = True

            # 2. Verificar tamaño
            size = file_path.stat().st_size
            result["size"] = size

            if size < 1024:  # < 1KB
                result["warnings"].append("file_too_small")
            elif size > 500 * 1024 * 1024:  # > 500MB
                result["warnings"].append("file_very_large")
            else:
                result["checks"]["size_ok"] = True

            # 3. Validar tipo de archivo
            is_valid = await self.file_validator.validate_file_type(file_path, "pdf")
            result["checks"]["type_valid"] = is_valid

            if not is_valid:
                result["warnings"].append("file_type_mismatch")

            # 4. Computar hash
            file_hash = await self.file_validator.compute_hash(file_path)
            result["hash"] = file_hash
            result["checks"]["hash_computed"] = True

            # 5. Verificar permisos
            if not file_path.is_file():
                result["warnings"].append("not_regular_file")
            else:
                result["checks"]["permissions_ok"] = True

            # Determinar si es seguro
            all_checks = all(result["checks"].values())
            no_critical_warnings = not any(w in result["warnings"] for w in ["file_type_mismatch", "not_regular_file"])

            result["safe"] = all_checks and no_critical_warnings

            logger.info(
                "sandbox_validation",
                file=file_path.name,
                safe=result["safe"],
                warnings=len(result["warnings"]),
            )

        except Exception as e:
            logger.error("sandbox_validation_error", file=file_path.name, error=str(e))
            result["warnings"].append(f"validation_error: {str(e)}")

        return result


class FileIntegrator:
    """Integrador que mueve archivos validados a sus ubicaciones finales."""

    def __init__(self):
        config.ensure_directories()

    async def integrate_paper(self, sandbox_path: Path, metadata: Optional[Dict] = None) -> Path:
        """Mover paper validado desde sandbox a Papers/.

        Args:
            sandbox_path: Ruta en Incoming/
            metadata: Metadata del paper

        Returns:
            Ruta final en Papers/
        """
        # Generar nombre de archivo limpio
        final_name = self._generate_filename(sandbox_path, metadata)
        final_path = config.papers_dir / final_name

        # Mover archivo
        shutil.move(str(sandbox_path), str(final_path))

        # Mover manifest si existe
        manifest_path = sandbox_path.with_suffix(sandbox_path.suffix + ".manifest.json")
        if manifest_path.exists():
            final_manifest = final_path.with_suffix(final_path.suffix + ".manifest.json")
            shutil.move(str(manifest_path), str(final_manifest))

        logger.info("paper_integrated", source=sandbox_path.name, destination=final_path.name)

        return final_path

    async def integrate_book(self, sandbox_path: Path, metadata: Optional[Dict] = None) -> Path:
        """Mover libro validado a Books/."""
        final_name = self._generate_filename(sandbox_path, metadata)
        final_path = config.books_dir / final_name

        shutil.move(str(sandbox_path), str(final_path))

        manifest_path = sandbox_path.with_suffix(sandbox_path.suffix + ".manifest.json")
        if manifest_path.exists():
            final_manifest = final_path.with_suffix(final_path.suffix + ".manifest.json")
            shutil.move(str(manifest_path), str(final_manifest))

        logger.info("book_integrated", source=sandbox_path.name, destination=final_path.name)

        return final_path

    @staticmethod
    def _generate_filename(original_path: Path, metadata: Optional[Dict] = None) -> str:
        """Generar nombre de archivo limpio y descriptivo.

        Args:
            original_path: Ruta original
            metadata: Metadata para generar nombre

        Returns:
            Nombre de archivo limpio
        """
        if metadata and metadata.get("title"):
            # Limpiar título para nombre de archivo
            title = metadata["title"][:100]  # Limitar longitud
            title = "".join(c if c.isalnum() or c in " -_" else "_" for c in title)
            title = "_".join(title.split())  # Espacios a underscores

            if metadata.get("year"):
                filename = f"{metadata['year']}_{title}{original_path.suffix}"
            else:
                filename = f"{title}{original_path.suffix}"
        else:
            # Usar nombre original si no hay metadata
            filename = original_path.name

        return filename


class RetentionPolicy:
    """Política de retención de archivos fallidos."""

    def __init__(self):
        self.retention_days = config.failed_download_retention_days

    async def cleanup_old_files(self, directory: Path) -> int:
        """Eliminar archivos antiguos según política de retención.

        Args:
            directory: Directorio a limpiar

        Returns:
            Número de archivos eliminados
        """
        if not directory.exists():
            return 0

        cutoff_date = datetime.now(timezone.utc) - timedelta(days=self.retention_days)
        deleted_count = 0

        for file_path in directory.rglob("*"):
            if not file_path.is_file():
                continue

            # Verificar fecha de modificación
            mtime = datetime.fromtimestamp(file_path.stat().st_mtime, tz=timezone.utc)

            if mtime < cutoff_date:
                try:
                    file_path.unlink()
                    deleted_count += 1
                    logger.debug(
                        "old_file_deleted", file=file_path.name, age_days=(datetime.now(timezone.utc) - mtime).days
                    )
                except Exception as e:
                    logger.error("file_deletion_error", file=file_path.name, error=str(e))

        if deleted_count > 0:
            logger.info("retention_cleanup_completed", deleted=deleted_count, directory=directory.name)

        return deleted_count


class Gatekeeper:
    """Orquestador principal del sistema de sandbox y integración."""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self.quota_manager = QuotaManager(db)
        self.sandbox_validator = SandboxValidator()
        self.integrator = FileIntegrator()
        self.retention = RetentionPolicy()
        self.alchemist = Alchemist()

        # Asegurar directorios
        config.ensure_directories()

    async def process_incoming(self) -> Dict[str, int]:
        """Procesar todos los archivos en Incoming/ (sandbox).

        Returns:
            Dict con estadísticas del procesamiento
        """
        stats = {
            "total": 0,
            "validated": 0,
            "integrated": 0,
            "failed": 0,
            "quarantined": 0,
        }

        if not config.incoming_dir.exists():
            logger.warning("incoming_dir_not_found", path=str(config.incoming_dir))
            return stats

        # Listar archivos en sandbox
        incoming_files = list(config.incoming_dir.glob("*.pdf"))
        stats["total"] = len(incoming_files)

        if stats["total"] == 0:
            logger.info("no_files_in_sandbox")
            return stats

        logger.info("processing_incoming_files", count=stats["total"])

        for file_path in incoming_files:
            try:
                # 1. Validar archivo
                validation = await self.sandbox_validator.validate_file(file_path)

                if not validation["safe"]:
                    logger.warning(
                        "file_failed_sandbox_validation", file=file_path.name, warnings=validation["warnings"]
                    )
                    stats["failed"] += 1
                    await self._quarantine_file(file_path, "validation_failed")
                    continue

                stats["validated"] += 1

                # 2. Procesar con Alchemist
                process_result = await self.alchemist.process_download(
                    file_path=file_path, url="unknown", doi=None, source_type="INCOMING"
                )

                if process_result["status"] != "SUCCESS":
                    logger.warning("file_processing_failed", file=file_path.name)
                    stats["failed"] += 1
                    await self._quarantine_file(file_path, "processing_failed")
                    continue

                # 3. Integrar a Papers/
                final_path = await self.integrator.integrate_paper(file_path, metadata=process_result.get("metadata"))

                stats["integrated"] += 1

                # 4. Actualizar base de datos
                await self.db.update_hunt_status_by_hash(
                    file_hash=validation["hash"], status=DownloadStatus.SUCCESS, file_path=str(final_path)
                )

                logger.info("file_integrated_successfully", file=final_path.name)

            except Exception as e:
                logger.error("incoming_processing_error", file=file_path.name, error=str(e))
                stats["failed"] += 1

        logger.info("incoming_processing_completed", stats=stats)

        return stats

    async def _quarantine_file(self, file_path: Path, reason: str) -> None:
        """Mover archivo fallido a cuarentena.

        Args:
            file_path: Ruta al archivo
            reason: Razón de cuarentena
        """
        quarantine_dir = config.incoming_dir / "quarantine"
        quarantine_dir.mkdir(exist_ok=True)

        new_path = quarantine_dir / f"{reason}_{file_path.name}"

        try:
            shutil.move(str(file_path), str(new_path))
            logger.info("file_quarantined", file=file_path.name, reason=reason)
        except Exception as e:
            logger.error("quarantine_error", file=file_path.name, error=str(e))

    async def cleanup_old_failures(self) -> int:
        """Limpiar archivos antiguos de cuarentena.

        Returns:
            Número de archivos eliminados
        """
        if not config.auto_archive_failed_downloads:
            return 0

        quarantine_dir = config.incoming_dir / "quarantine"
        deleted = await self.retention.cleanup_old_files(quarantine_dir)

        return deleted

    async def trigger_brain_update(self) -> bool:
        """Disparar actualización del RAG Brain.

        Returns:
            True si se ejecutó correctamente
        """
        try:
            # Path al script de actualización
            update_script = Path("D:/01_Capital_Workstation/98_Maintenance/Scripts/update_brain.bat")

            if not update_script.exists():
                logger.warning("brain_update_script_not_found", path=str(update_script))
                return False

            logger.info("triggering_brain_update")

            # Ejecutar script en background
            import subprocess

            subprocess.Popen([str(update_script)], shell=True)

            logger.info("brain_update_triggered")
            return True

        except Exception as e:
            logger.error("brain_update_error", error=str(e))
            return False

    async def get_stats(self) -> Dict[str, any]:
        """Obtener estadísticas del gatekeeper.

        Returns:
            Dict con métricas
        """
        stats = {
            "incoming_count": len(list(config.incoming_dir.glob("*.pdf"))),
            "papers_count": len(list(config.papers_dir.glob("*.pdf"))),
            "books_count": len(list(config.books_dir.glob("*.pdf"))),
            "quarantine_count": 0,
            "quota_used_today": 0,
            "quota_limit": config.max_downloads_per_day,
        }

        quarantine_dir = config.incoming_dir / "quarantine"
        if quarantine_dir.exists():
            stats["quarantine_count"] = len(list(quarantine_dir.glob("*")))

        has_quota, used, limit = await self.quota_manager.check_quota()
        stats["quota_used_today"] = used
        stats["quota_limit"] = limit

        return stats
