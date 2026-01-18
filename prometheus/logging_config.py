"""
PROMETHEUS v3.0 - Structured Logging System
Logging con structlog para trazabilidad de grado industrial
"""

import logging
import sys
from pathlib import Path
from typing import Any

import structlog
from structlog.types import EventDict, WrappedLogger

from prometheus.config import config


def add_prometheus_context(logger: WrappedLogger, method_name: str, event_dict: EventDict) -> EventDict:
    """Añadir contexto de Prometheus a todos los logs."""
    event_dict["environment"] = config.prometheus_env
    event_dict["system"] = "prometheus-v3"
    return event_dict


def setup_logging() -> None:
    """Configurar sistema de logging estructurado."""

    # Crear directorio de logs
    log_dir = Path("d:/01_Capital_Workstation/03_Logs/05_Deep_Researcher")
    log_dir.mkdir(parents=True, exist_ok=True)

    # Configurar nivel de logging
    log_level = getattr(logging, config.prometheus_log_level.upper(), logging.INFO)

    # Configurar logging estándar de Python
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )

    # Añadir file handler
    file_handler = logging.FileHandler(log_dir / "prometheus.log", encoding="utf-8")
    file_handler.setLevel(log_level)
    logging.root.addHandler(file_handler)

    # Configurar structlog
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            add_prometheus_context,
            structlog.processors.UnicodeDecoder(),
            structlog.processors.JSONRenderer()
            if config.prometheus_env == "production"
            else structlog.dev.ConsoleRenderer(colors=True),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> Any:
    """Obtener logger estructurado.

    Args:
        name: Nombre del módulo (usar __name__)

    Returns:
        Logger estructurado con contexto
    """
    return structlog.get_logger(name)
