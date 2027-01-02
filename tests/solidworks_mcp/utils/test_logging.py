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


def test_tracebacks_do_not_print_variable_values(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """No sink prints the value of a variable, such as a key, in a traceback."""
    from functools import partial

    from solidworks_mcp.utils import logging as logging_mod

    logger = logging_mod.logger
    # An earlier test may have replaced add() on the shared logger.
    monkeypatch.setattr(logger, "add", partial(type(logger).add, logger))
    log_file = tmp_path / "app.log"
    setup_logging(SimpleNamespace(log_level="INFO", log_file=log_file))

    def call(api_key: str) -> None:
        raise RuntimeError(f"failed for {len(api_key)}")

    try:
        call("-".join(["FAKE", "KEY", "PROBE"]))
    except RuntimeError:
        logger.exception("call failed")
    finally:
        logger.remove()

    outputs = {
        "stderr": capsys.readouterr().err,
        "file": log_file.read_text(encoding="utf-8"),
    }
    for name, output in outputs.items():
        assert "RuntimeError" in output, name
        assert "FAKE-KEY-PROBE" not in output, name


def test_braces_in_the_log_path_are_literal(tmp_path: Path, monkeypatch) -> None:
    """Loguru formats a path: ``{id}`` stopped the server at start-up."""
    from functools import partial

    from solidworks_mcp.utils import logging as logging_mod

    logger = logging_mod.logger
    monkeypatch.setattr(logger, "add", partial(type(logger).add, logger))
    log_file = tmp_path / "{id}" / "{time} }a{.log"
    try:
        setup_logging(SimpleNamespace(log_level="INFO", log_file=log_file))
    finally:
        logger.remove()

    assert "Logging configured" in log_file.read_text(encoding="utf-8")
    assert [f.name for f in tmp_path.rglob("*")] == ["{id}", "{time} }a{.log"]
