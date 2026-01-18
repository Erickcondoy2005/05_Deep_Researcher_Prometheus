"""
PROMETHEUS v3.0 - Deep Knowledge Acquisition System
Sistema autónomo de adquisición de conocimiento con resiliencia de grado militar
"""

__version__ = "3.0.0"
__author__ = "Capital Workstation"

from prometheus.config import config
from prometheus.database import db_manager
from prometheus.hunter import DownloadTarget, hunter
from prometheus.logging_config import get_logger, setup_logging
from prometheus.models import DownloadStatus, SourceType

__all__ = [
    "config",
    "db_manager",
    "hunter",
    "DownloadTarget",
    "setup_logging",
    "get_logger",
    "DownloadStatus",
    "SourceType",
]
