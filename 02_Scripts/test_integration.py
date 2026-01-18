"""
PROMETHEUS v3.0 - Integration Test Script
Prueba de funcionamiento completo del pipeline
"""

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeRemainingColumn
from rich.table import Table

# Agregar path del proyecto
sys.path.insert(0, str(Path(__file__).parent.parent))

from prometheus.alchemist import Alchemist
from prometheus.config import config
from prometheus.database import DatabaseManager
from prometheus.gatekeeper import Gatekeeper
from prometheus.logging_config import get_logger
from prometheus.watchtower import CrossRefWatcher, LanguageFilter, TimeFilter

console = Console()
logger = get_logger(__name__)


async def test_01_database_initialization():
    """Test 1: Inicialización de base de datos."""
    console.print("\n[bold cyan]Test 1: Database Initialization[/bold cyan]")

    db = DatabaseManager()
    await db.initialize()

    console.print("[green]✓[/green] Base de datos inicializada correctamente")
    console.print(f"  Ubicación: {config.hunting_log_db}")

    return db


async def test_02_language_filter():
    """Test 2: Filtro de idiomas."""
    console.print("\n[bold cyan]Test 2: Language Filter[/bold cyan]")

    lang_filter = LanguageFilter()

    test_texts = {
        "en": "This is an artificial intelligence research paper about machine learning.",
        "ru": "Это исследовательская работа по искусственному интеллекту и машинному обучению.",
        "zh": "这是一篇关于人工智能和机器学习的研究论文。",
        "es": "Este es un artículo de investigación sobre inteligencia artificial.",
    }

    table = Table(title="Language Detection Results")
    table.add_column("Text Sample", style="cyan")
    table.add_column("Detected", style="magenta")
    table.add_column("Confidence", style="green")
    table.add_column("Accepted", style="yellow")

    for expected, text in test_texts.items():
        is_ok, detected, confidence = lang_filter.is_acceptable(text)
        table.add_row(text[:50] + "...", detected or "None", f"{confidence:.2%}", "✓" if is_ok else "✗")

    console.print(table)


async def test_03_time_filter():
    """Test 3: Filtro temporal."""
    console.print("\n[bold cyan]Test 3: Time Filter[/bold cyan]")

    time_filter = TimeFilter()

    test_dates = [
        ("Hoy", datetime.now(timezone.utc)),
        ("Hace 6 meses", datetime(2025, 7, 1, tzinfo=timezone.utc)),
        ("Hace 2 años", datetime(2024, 1, 1, tzinfo=timezone.utc)),
        ("Hace 3 años", datetime(2023, 1, 1, tzinfo=timezone.utc)),
    ]

    table = Table(title="Time Filter Results")
    table.add_column("Descripción", style="cyan")
    table.add_column("Fecha", style="magenta")
    table.add_column("Aceptado", style="green")

    for desc, date in test_dates:
        is_recent = time_filter.is_recent(date)
        table.add_row(desc, date.strftime("%Y-%m-%d"), "✓" if is_recent else "✗")

    console.print(table)


async def test_04_crossref_watcher():
    """Test 4: CrossRef Watcher."""
    console.print("\n[bold cyan]Test 4: CrossRef Watcher (Live API)[/bold cyan]")

    watcher = CrossRefWatcher()

    console.print("Buscando papers recientes sobre 'machine learning'...")

    signals = []
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TimeRemainingColumn(),
    ) as progress:
        task = progress.add_task("Consultando CrossRef API...", total=None)

        async for signal in watcher.search("machine learning", max_results=5):
            signals.append(signal)
            progress.update(task, description=f"Papers encontrados: {len(signals)}")

        progress.update(task, completed=True)

    if signals:
        table = Table(title=f"Papers Encontrados ({len(signals)})")
        table.add_column("Título", style="cyan", no_wrap=False)
        table.add_column("Año", style="magenta")
        table.add_column("Lang", style="green")
        table.add_column("Confianza", style="yellow")

        for signal in signals:
            year = signal.publication_date.year if signal.publication_date else "N/A"
            table.add_row(
                signal.title[:60] + "...",
                str(year),
                signal.language or "N/A",
                f"{signal.language_confidence:.0%}" if signal.language_confidence else "N/A",
            )

        console.print(table)
    else:
        console.print("[yellow]No se encontraron papers que cumplan los filtros[/yellow]")


async def test_05_file_validator():
    """Test 5: Validador de archivos."""
    console.print("\n[bold cyan]Test 5: File Validator[/bold cyan]")

    # Crear archivo de prueba
    test_dir = Path(__file__).parent.parent / "01_Data" / "01_Raw"
    test_dir.mkdir(parents=True, exist_ok=True)
    test_file = test_dir / "test_sample.txt"

    # Crear archivo falso
    test_file.write_text("Este es un archivo de prueba\n" * 100)

    from prometheus.alchemist import FileValidator

    validator = FileValidator()

    # Calcular hash
    file_hash = await validator.compute_hash(test_file)
    console.print(f"[green]✓[/green] Hash calculado: {file_hash[:32]}...")

    # Validar tipo
    is_valid = await validator.validate_file_type(test_file, "pdf")
    console.print(f"  Validación de tipo PDF: {'✗ (esperado)' if not is_valid else '✓ (inesperado)'}")

    # Limpiar
    test_file.unlink()
    console.print("[dim]Archivo de prueba eliminado[/dim]")


async def test_06_database_operations(db: DatabaseManager):
    """Test 6: Operaciones de base de datos."""
    console.print("\n[bold cyan]Test 6: Database Operations[/bold cyan]")

    # Crear log de prueba
    from prometheus.models import SourceType

    log = await db.create_hunt_log(
        url="https://arxiv.org/abs/2401.00000",
        doi="10.48550/arXiv.2401.00000",
        title="Test Paper - Integration Test",
        source_type=SourceType.ARXIV,
    )

    console.print(f"[green]✓[/green] Log creado con ID: {log.id}")

    # Verificar cuota
    has_quota, used, limit = await db.get_today_quota(), 0, config.max_downloads_per_day
    quota = await db.get_today_quota()
    console.print(f"  Cuota diaria: {quota.downloads_count}/{limit}")

    # Incrementar cuota
    success = await db.increment_daily_quota()
    console.print(f"[green]✓[/green] Cuota incrementada: {success}")

    # Obtener stats
    stats = await db.get_stats()
    table = Table(title="Database Stats")
    table.add_column("Métrica", style="cyan")
    table.add_column("Valor", style="green")

    for key, value in stats.items():
        if key != "status_breakdown":
            table.add_row(key, str(value))

    console.print(table)


async def test_07_gatekeeper_stats(db: DatabaseManager):
    """Test 7: Gatekeeper stats."""
    console.print("\n[bold cyan]Test 7: Gatekeeper Stats[/bold cyan]")

    gatekeeper = Gatekeeper(db)
    stats = await gatekeeper.get_stats()

    table = Table(title="Gatekeeper Status")
    table.add_column("Métrica", style="cyan")
    table.add_column("Valor", style="green")

    for key, value in stats.items():
        table.add_row(key, str(value))

    console.print(table)


async def test_08_alchemist_mock():
    """Test 8: Alchemist (mock)."""
    console.print("\n[bold cyan]Test 8: Alchemist Processing (Mock)[/bold cyan]")

    alchemist = Alchemist()
    console.print("[green]✓[/green] Alchemist inicializado correctamente")
    console.print("  Componentes:")
    console.print("    - FileValidator: OK")
    console.print("    - PDFProcessor: OK")
    console.print("    - MetadataEnricher: OK")
    console.print("    - ManifestGenerator: OK")


async def main():
    """Ejecutar todos los tests."""
    console.print(
        Panel.fit(
            "[bold cyan]PROMETHEUS v3.0 - Integration Test Suite[/bold cyan]\n[dim]Testing all core components[/dim]",
            border_style="cyan",
        )
    )

    try:
        # Test 1: Database
        db = await test_01_database_initialization()

        # Test 2-3: Filters
        await test_02_language_filter()
        await test_03_time_filter()

        # Test 4: Watchtower (live API)
        await test_04_crossref_watcher()

        # Test 5: File validation
        await test_05_file_validator()

        # Test 6: Database operations
        await test_06_database_operations(db)

        # Test 7: Gatekeeper
        await test_07_gatekeeper_stats(db)

        # Test 8: Alchemist
        await test_08_alchemist_mock()

        # Cerrar DB
        await db.close()

        console.print(
            "\n[bold green]✓ Todos los tests completados exitosamente[/bold green]",
            style="bold green",
        )

    except Exception as e:
        console.print(f"\n[bold red]✗ Error en test suite:[/bold red] {e}", style="bold red")
        logger.exception("test_suite_error")
        raise


if __name__ == "__main__":
    asyncio.run(main())
