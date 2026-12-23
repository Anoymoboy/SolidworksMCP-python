"""Tests for solidworks_mcp.utils.logging."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from solidworks_mcp.utils.logging import setup_logging

# ---------------------------------------------------------------------------
# setup_logging branches
# ---------------------------------------------------------------------------


def test_setup_logging_console_only(tmp_path: Path) -> None:
    """setup_logging with no log_file should add one stderr sink."""
    config = SimpleNamespace(
        log_level="DEBUG",
        log_file=None,
    )
    # Should complete without error
    setup_logging(config)


def test_setup_logging_with_log_file(tmp_path: Path) -> None:
    """setup_logging should create parent directory and add file sink."""
    log_file = tmp_path / "logs" / "app.log"
    config = SimpleNamespace(
        log_level="INFO",
        log_file=log_file,
    )
    setup_logging(config)
    # Parent directory should exist now
    assert log_file.parent.exists()
