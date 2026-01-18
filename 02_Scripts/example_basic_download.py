"""
PROMETHEUS v3.0 - Example Script: Basic Download Test
Ejemplo de uso del Hunter para descargar un paper de arXiv
"""

import asyncio
import sys
from pathlib import Path

# Añadir directorio padre al path
sys.path.insert(0, str(Path(__file__).parent.parent))

from prometheus import (
    DownloadTarget,
    SourceType,
    config,
    db_manager,
    get_logger,
    hunter,
    setup_logging,
)

logger = get_logger(__name__)


async def main():
    """Función principal de ejemplo."""

    # Setup
    logger.info("=== PROMETHEUS v3.0 - Basic Download Test ===")
    setup_logging()

    # Asegurar directorios
    config.ensure_directories()

    # Inicializar database
    logger.info("Initializing database...")
    await db_manager.initialize()

    # Mostrar stats iniciales
    stats = await db_manager.get_stats()
    logger.info("initial_stats", **stats)

    # Crear targets de prueba (papers recientes de arXiv)
    targets = [
        DownloadTarget(
            url="https://arxiv.org/pdf/2401.12345.pdf",  # URL de ejemplo
            doi="10.48550/arXiv.2401.12345",
            title="Example Paper 1: Deep Learning for Time Series",
            source_type=SourceType.ARXIV,
            metadata={
                "authors": ["John Doe", "Jane Smith"],
                "publication_date": "2024-01-15",
            },
        ),
        DownloadTarget(
            url="https://arxiv.org/pdf/2401.67890.pdf",  # URL de ejemplo
            doi="10.48550/arXiv.2401.67890",
            title="Example Paper 2: Quantum Machine Learning",
            source_type=SourceType.ARXIV,
            metadata={
                "authors": ["Alice Johnson"],
                "publication_date": "2024-01-20",
            },
        ),
    ]

    # Ejecutar downloads
    logger.info(f"Starting download of {len(targets)} targets...")

    for idx, target in enumerate(targets, 1):
        logger.info("processing_target", index=idx, total=len(targets), url=target.url, title=target.title)

        file_path = await hunter.hunt(target)

        if file_path:
            logger.info("target_success", index=idx, file_path=str(file_path))
        else:
            logger.warning("target_failed", index=idx, url=target.url)

    # Mostrar stats finales
    logger.info("Download batch completed. Fetching final stats...")
    stats = await db_manager.get_stats()
    logger.info("final_stats", **stats)

    # Cleanup
    await db_manager.close()
    logger.info("=== PROMETHEUS Test Complete ===")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        sys.exit(0)
    except Exception as e:
        logger.error("fatal_error", error=str(e), exc_info=True)
        sys.exit(1)
