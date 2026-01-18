"""
PROMETHEUS v3.0 - Main Orchestrator
Sistema autónomo de adquisición de conocimiento vanguardista
"""

import asyncio
import signal
from pathlib import Path
from typing import Optional

from prometheus.alchemist import Alchemist
from prometheus.config import config
from prometheus.database import DatabaseManager
from prometheus.gatekeeper import Gatekeeper
from prometheus.logging_config import get_logger
from prometheus.watchtower import Watchtower
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

console = Console()
logger = get_logger(__name__)


class PrometheusEngine:
    """Motor principal de Prometheus."""

    def __init__(self):
        self.db: Optional[DatabaseManager] = None
        self.watchtower: Optional[Watchtower] = None
        self.gatekeeper: Optional[Gatekeeper] = None
        self.alchemist: Optional[Alchemist] = None
        self.running = False

        # Stats
        self.stats = {
            "signals_detected": 0,
            "downloads_attempted": 0,
            "downloads_success": 0,
            "downloads_failed": 0,
            "files_processed": 0,
            "files_integrated": 0,
        }

    async def initialize(self) -> None:
        """Inicializar todos los componentes."""
        console.print(
            Panel.fit(
                "[bold cyan]PROMETHEUS v3.0[/bold cyan]\n"
                "[dim]Autonomous Knowledge Acquisition System[/dim]\n"
                f"[yellow]Entorno: {config.prometheus_env}[/yellow]",
                border_style="cyan",
            )
        )

        logger.info("prometheus_initializing")

        # Inicializar DB
        console.print("\n[cyan]→[/cyan] Inicializando base de datos...")
        self.db = DatabaseManager()
        await self.db.initialize()
        console.print("[green]✓[/green] Base de datos lista")

        # Inicializar componentes
        console.print("[cyan]→[/cyan] Inicializando Watchtower (Signal Detection)...")
        self.watchtower = Watchtower()
        console.print("[green]✓[/green] Watchtower activo")

        console.print("[cyan]→[/cyan] Inicializando Gatekeeper (Sandbox)...")
        self.gatekeeper = Gatekeeper(self.db)
        console.print("[green]✓[/green] Gatekeeper activo")

        console.print("[cyan]→[/cyan] Inicializando Alchemist (Processor)...")
        self.alchemist = Alchemist()
        console.print("[green]✓[/green] Alchemist activo")

        # Asegurar directorios
        console.print("[cyan]→[/cyan] Verificando estructura de directorios...")
        config.ensure_directories()
        console.print("[green]✓[/green] Directorios OK")

        logger.info("prometheus_initialized")
        console.print("\n[bold green]Sistema Prometheus inicializado correctamente[/bold green]\n")

    async def run_acquisition_cycle(self, queries: list[str], max_papers: int = 10) -> None:
        """Ejecutar un ciclo completo de adquisición.

        Args:
            queries: Lista de queries de búsqueda
            max_papers: Máximo de papers a procesar en este ciclo
        """
        console.print(
            Panel.fit(
                f"[bold]Ciclo de Adquisición[/bold]\nQueries: {len(queries)}\nMax papers: {max_papers}",
                border_style="yellow",
            )
        )

        logger.info("acquisition_cycle_started", queries=queries, max_papers=max_papers)

        # Fase 1: Signal Detection (Watchtower)
        console.print("\n[bold cyan]Fase 1: Signal Detection[/bold cyan]")
        signals = await self._collect_signals(queries, max_papers)
        self.stats["signals_detected"] += len(signals)

        if not signals:
            console.print("[yellow]No se detectaron señales que cumplan los filtros[/yellow]")
            return

        # Fase 2: Retrieval (Hunter)
        console.print(f"\n[bold cyan]Fase 2: Retrieval[/bold cyan] ({len(signals)} targets)")
        downloaded_files = await self._download_signals(signals)
        self.stats["downloads_attempted"] += len(signals)
        self.stats["downloads_success"] += len(downloaded_files)
        self.stats["downloads_failed"] += len(signals) - len(downloaded_files)

        # Fase 3: Processing (Alchemist)
        console.print(f"\n[bold cyan]Fase 3: Processing[/bold cyan] ({len(downloaded_files)} files)")
        await self._process_downloads(downloaded_files)

        # Fase 4: Integration (Gatekeeper)
        console.print("\n[bold cyan]Fase 4: Integration[/bold cyan]")
        integration_stats = await self.gatekeeper.process_incoming()
        self.stats["files_integrated"] += integration_stats["integrated"]

        # Fase 5: Cleanup
        console.print("\n[bold cyan]Fase 5: Cleanup[/bold cyan]")
        deleted = await self.gatekeeper.cleanup_old_failures()
        console.print(f"[dim]Archivos antiguos eliminados: {deleted}[/dim]")

        logger.info("acquisition_cycle_completed", stats=self.stats)

    async def _collect_signals(self, queries: list[str], max_papers: int) -> list:
        """Recolectar señales del Watchtower."""
        signals = []

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Escaneando fuentes...", total=len(queries))

            for query in queries:
                # Por ahora usar solo CrossRef (stub)
                async for signal in self.watchtower.crossref.search(query, max_results=max_papers // len(queries)):
                    signals.append(signal)

                    if len(signals) >= max_papers:
                        break

                progress.advance(task)

                if len(signals) >= max_papers:
                    break

        console.print(f"[green]✓[/green] Detectadas {len(signals)} señales válidas")
        return signals

    async def _download_signals(self, signals: list) -> list[Path]:
        """Descargar papers desde señales."""
        downloaded = []

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            console=console,
        ) as progress:
            task = progress.add_task("Descargando papers...", total=len(signals))

            for signal in signals:
                try:
                    # Crear log en DB
                    log = await self.db.create_hunt_log(
                        url=signal.url,
                        doi=signal.doi,
                        title=signal.title,
                        source_type=signal.source_type,
                        publication_date=signal.publication_date,
                        language=signal.language,
                    )

                    # Por ahora, stub de descarga (no implementar descarga real aún)
                    # En producción, usar Hunter aquí
                    logger.debug("download_stubbed", title=signal.title[:50])

                    progress.advance(task)

                except Exception as e:
                    logger.error("download_error", signal=signal.title[:50], error=str(e))
                    progress.advance(task)

        console.print(f"[green]✓[/green] Descargados {len(downloaded)} archivos")
        return downloaded

    async def _process_downloads(self, files: list[Path]) -> None:
        """Procesar archivos descargados con Alchemist."""
        if not files:
            console.print("[dim]No hay archivos para procesar[/dim]")
            return

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            console=console,
        ) as progress:
            task = progress.add_task("Procesando archivos...", total=len(files))

            for file_path in files:
                result = await self.alchemist.process_download(file_path, url="unknown", doi=None)

                if result["status"] == "SUCCESS":
                    self.stats["files_processed"] += 1

                progress.advance(task)

        console.print(f"[green]✓[/green] Procesados {self.stats['files_processed']} archivos")

    async def show_status(self) -> None:
        """Mostrar estado actual del sistema."""
        # Stats de Gatekeeper
        gk_stats = await self.gatekeeper.get_stats()

        # Stats de DB
        db_stats = await self.db.get_stats()

        # Tabla de estado
        table = Table(title="Estado del Sistema Prometheus", show_header=True)
        table.add_column("Componente", style="cyan")
        table.add_column("Métrica", style="magenta")
        table.add_column("Valor", style="green", justify="right")

        # Gatekeeper
        table.add_row("Gatekeeper", "Papers en sandbox", str(gk_stats["incoming_count"]))
        table.add_row("", "Papers integrados", str(gk_stats["papers_count"]))
        table.add_row("", "En cuarentena", str(gk_stats["quarantine_count"]))
        table.add_row("", "", "")

        # Cuota
        table.add_row("Cuota Diaria", "Usada hoy", f"{gk_stats['quota_used_today']}/{gk_stats['quota_limit']}")
        table.add_row("", "", "")

        # Database
        table.add_row("Base de Datos", "Total descargas", str(db_stats["total_downloads"]))
        table.add_row("", "Éxitos", str(db_stats["success_count"]))
        table.add_row("", "Tasa éxito", f"{db_stats['success_rate']}%")

        console.print(table)

    async def shutdown(self) -> None:
        """Apagar sistema de forma ordenada."""
        console.print("\n[yellow]Apagando Prometheus...[/yellow]")

        if self.watchtower:
            self.watchtower.stop()

        if self.db:
            await self.db.close()

        logger.info("prometheus_shutdown", stats=self.stats)
        console.print("[green]✓[/green] Sistema apagado correctamente")


async def main():
    """Punto de entrada principal."""
    engine = PrometheusEngine()

    # Handler para shutdown graceful
    def signal_handler(sig, frame):
        console.print("\n[yellow]Señal de interrupción recibida...[/yellow]")
        engine.running = False

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        # Inicializar
        await engine.initialize()

        # Mostrar estado inicial
        await engine.show_status()

        # Ejecutar ciclo de adquisición
        queries = [
            "artificial intelligence",
            "machine learning",
            "deep learning",
        ]

        await engine.run_acquisition_cycle(queries, max_papers=5)

        # Mostrar estado final
        console.print("\n")
        await engine.show_status()

        # Mostrar resumen
        console.print(
            Panel.fit(
                f"[bold green]Ciclo Completado[/bold green]\n"
                f"Señales detectadas: {engine.stats['signals_detected']}\n"
                f"Descargas exitosas: {engine.stats['downloads_success']}\n"
                f"Archivos integrados: {engine.stats['files_integrated']}",
                border_style="green",
            )
        )

    except Exception as e:
        console.print(f"\n[bold red]Error fatal:[/bold red] {e}", style="bold red")
        logger.exception("fatal_error")
        raise

    finally:
        await engine.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
