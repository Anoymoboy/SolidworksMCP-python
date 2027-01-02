"""convert_file_format and batch_export as tools, on the mock adapter."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from solidworks_mcp.adapters import mock_adapter as _mock
from solidworks_mcp.tools.export import register_export_tools
from solidworks_mcp.tools.file_management import register_file_management_tools


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_seconds: float) -> None:
        return None

    monkeypatch.setattr(_mock.asyncio, "sleep", instant)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config, tmp_path: Path) -> None:  # noqa: ANN001
    await register_file_management_tools(mcp_server, mock_adapter, mock_config)
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    part = tmp_path / "a.sldprt"
    part.write_bytes(b"sw")

    converted = await tools["convert_file_format"](
        {"source_file": str(part), "target_format": "step"}
    )
    batch = await tools["batch_export"](
        {
            "source_directory": str(tmp_path),
            "output_directory": str(tmp_path / "out"),
            "export_format": "stl",
        }
    )
    no_format = await tools["batch_export"](
        {"source_directory": str(tmp_path), "output_directory": str(tmp_path)}
    )
    wrong = await tools["convert_file_format"](
        {"source_file": str(part), "target_format": "pdf"}
    )
    missing = await tools["convert_file_format"](
        {"source_file": str(tmp_path / "none.sldprt"), "target_format": "step"}
    )

    assert converted["message"] == (
        f"Converted a.sldprt to step: {tmp_path / 'a.step'} (2048 bytes)"
    )
    assert batch["message"] == "Exported 1 of 1 file(s) to stl; 0 skipped, 0 failed"
    assert no_format["error_type"] == "invalid_input"
    assert wrong["error_type"] == "invalid_input"
    assert missing["error_type"] == "not_found"


@pytest.mark.asyncio
async def test_what_was_not_put_back_is_in_the_message(
    mcp_server,  # noqa: ANN001
    mock_adapter,  # noqa: ANN001
    mock_config,  # noqa: ANN001
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await register_file_management_tools(mcp_server, mock_adapter, mock_config)
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    part = tmp_path / "a.sldprt"
    part.write_bytes(b"sw")

    async def stuck(*_args: Any) -> str:
        return "was left open: still open"

    monkeypatch.setattr(mock_adapter, "_close_source", stuck)
    batch = await tools["batch_export"](
        {
            "source_directory": str(tmp_path),
            "output_directory": str(tmp_path / "out"),
            "export_format": "stl",
        }
    )
    await mock_adapter.close_model()
    converted = await tools["convert_file_format"](
        {"source_file": str(part), "target_format": "step"}
    )

    note = f". Note: {part} was left open: still open"
    assert converted["message"].endswith(note) and batch["message"].endswith(note)
    assert converted["data"]["closed"] is False


@pytest.mark.asyncio
async def test_the_mock_leaves_a_changed_source_open(
    mock_adapter,  # noqa: ANN001
    tmp_path: Path,
) -> None:
    part = tmp_path / "a.sldprt"
    part.write_bytes(b"sw")
    real = mock_adapter.export_file

    async def edited(*args: Any, **kwargs: Any) -> Any:
        mock_adapter._modified_paths.add(str(part))
        return await real(*args, **kwargs)

    mock_adapter.export_file = edited
    result = await mock_adapter.convert_file_format(str(part), "step")

    assert result.data["closed"] is False and str(part) in mock_adapter._models
    assert result.data["warnings"] == [f"{part} was left open: it has unsaved changes"]
