"""
PROMETHEUS v3.0 - Stats Viewer
Script para visualizar estadísticas de la base de datos
"""

import asyncio
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

sys.path.insert(0, str(Path(__file__).parent.parent))

from prometheus import DownloadStatus, db_manager, setup_logging

console = Console()


async def main():
    """Mostrar estadísticas con Rich."""

    setup_logging()
    await db_manager.initialize()

    # Obtener stats generales
    stats = await db_manager.get_stats()

    # Panel principal
    console.print(Panel.fit("📊 [bold cyan]PROMETHEUS v3.0[/bold cyan] - Statistics Dashboard", border_style="cyan"))

    # Tabla de stats generales
    general_table = Table(title="General Statistics", show_header=False)
    general_table.add_column("Metric", style="cyan")
    general_table.add_column("Value", style="green", justify="right")

    general_table.add_row("Total Downloads", str(stats["total_downloads"]))
    general_table.add_row("Success Count", str(stats["success_count"]))
    general_table.add_row("Success Rate", f"{stats['success_rate']}%")
    general_table.add_row("Today Quota", f"{stats['today_quota_used']}/{stats['today_quota_limit']}")

    console.print(general_table)
    console.print()

    # Tabla de status breakdown
    if stats["status_breakdown"]:
        status_table = Table(title="Status Breakdown")
        status_table.add_column("Status", style="cyan")
        status_table.add_column("Count", style="yellow", justify="right")

        for status, count in stats["status_breakdown"].items():
            status_table.add_row(str(status), str(count))

        console.print(status_table)
        console.print()

    # Obtener logs recientes
    recent_logs = await db_manager.get_logs_by_status(DownloadStatus.SUCCESS, limit=10)

    if recent_logs:
        logs_table = Table(title="Recent Successful Downloads (Last 10)")
        logs_table.add_column("ID", style="dim")
        logs_table.add_column("Title", style="cyan", max_width=50)
        logs_table.add_column("Source", style="green")
        logs_table.add_column("Date", style="yellow")

        for log in recent_logs:
            logs_table.add_row(
                str(log.id),
                log.title or "N/A",
                str(log.source_type.value),
                log.completed_at.strftime("%Y-%m-%d %H:%M") if log.completed_at else "N/A",
            )

        console.print(logs_table)

    # Cleanup
    await db_manager.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted by user[/yellow]")
        sys.exit(0)
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        sys.exit(1)
