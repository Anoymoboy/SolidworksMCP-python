"""Logging configuration for SolidWorks MCP Server."""

import sys
from pathlib import Path
from typing import Any

from loguru import logger

from ..config import SolidWorksMCPConfig


def setup_logging(config: SolidWorksMCPConfig) -> None:
    """Configure application and audit logging sinks.

    Args:
        config (SolidWorksMCPConfig): Configuration values for the operation.

    Returns:
        None: None.
    """
    # Remove default handler
    logger.remove()

    # Every sink sets diagnose=False: loguru otherwise prints the value of each
    # variable in a traceback, which puts keys and private paths in the log.

    # Console logging
    logger.add(
        sys.stderr,
        level=config.log_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
        "<level>{message}</level>",
        colorize=True,
        diagnose=False,
    )

    # File logging
    if config.log_file:
        # Ensure log directory exists
        config.log_file.parent.mkdir(parents=True, exist_ok=True)

        logger.add(
            config.log_file,
            level=config.log_level,
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
            rotation="10 MB",
            retention="1 week",
            diagnose=False,
        )

    # Audit logging for security
    if config.enable_audit_logging:
        audit_log = (
            config.log_file.parent / "audit.log"
            if config.log_file
            else Path("audit.log")
        )
        audit_log.parent.mkdir(parents=True, exist_ok=True)

        logger.add(
            audit_log,
            level="INFO",
            format="{time:YYYY-MM-DD HH:mm:ss} | AUDIT | {extra[audit_type]} | {message}",
            filter=lambda record: "audit" in record["extra"],
            rotation="1 day",
            retention="30 days",
            compression="gz",
            diagnose=False,
        )

    logger.info("Logging configured")


def get_audit_logger() -> Any:
    """Create a logger bound to audit metadata.

    Returns:
        Any: The result produced by the operation.
    """
    return logger.bind(audit=True)
