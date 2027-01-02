"""Logging configuration for SolidWorks MCP Server."""

import sys

from loguru import logger

from ..config import SolidWorksMCPConfig


def setup_logging(config: SolidWorksMCPConfig) -> None:
    """Configure the application logging sinks.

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

        # Loguru formats the path ({time}): a brace in a folder's name is
        # only a brace.
        path = str(config.log_file).replace("{", "{{").replace("}", "}}")
        logger.add(
            path,
            level=config.log_level,
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} | {message}",
            rotation="10 MB",
            retention="1 week",
            diagnose=False,
        )

    logger.info("Logging configured")
