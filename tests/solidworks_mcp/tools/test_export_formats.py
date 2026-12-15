"""The Parasolid, 3MF, ACIS, AMF, IFC and VDA-FS export tools on the mock adapter."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.tools.export import register_export_tools


async def _tools(mcp_server, mock_adapter, mock_config) -> dict[str, Any]:  # noqa: ANN001
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    return {t.name: t.fn for t in await mcp_server.list_tools()}


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config, tmp_path: Any) -> None:  # noqa: ANN001
    tools = await _tools(mcp_server, mock_adapter, mock_config)
    await mock_adapter.create_part()

    parasolid = await tools["export_parasolid"]({"file_path": str(tmp_path / "a.x_t")})
    mesh = await tools["export_3mf"]({"file_path": str(tmp_path / "a.3mf")})
    wrong = await tools["export_3mf"]({"file_path": str(tmp_path / "a.stl")})

    assert parasolid["message"].startswith("Exported Parasolid (text, ")
    assert parasolid["data"]["encoding"] == "text"
    assert mesh["message"].startswith(
        "Exported 3MF: 12 triangles, box [60.0, 40.0, 10.0] mm"
    )
    assert wrong["status"] == "error" and wrong["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_a_file_not_written(
    mcp_server, mock_adapter, mock_config, tmp_path: Any
) -> None:  # noqa: ANN001
    tools = await _tools(mcp_server, mock_adapter, mock_config)
    mock_adapter.export_file = AsyncMock(
        return_value=AdapterResult(status=AdapterResultStatus.SUCCESS, data=None)
    )

    result = await tools["export_parasolid"]({"file_path": str(tmp_path / "gone.x_b")})

    assert result["status"] == "error" and result["error_type"] == "operation_failed"
    assert "did not write 'gone.x_b'" in result["message"]


@pytest.mark.asyncio
async def test_sat_amf_ifc_vda(
    mcp_server, mock_adapter, mock_config, tmp_path: Any
) -> None:  # noqa: ANN001
    tools = await _tools(mcp_server, mock_adapter, mock_config)
    await mock_adapter.create_part()

    sat = await tools["export_sat"]({"file_path": str(tmp_path / "a.sat")})
    amf = await tools["export_amf"]({"file_path": str(tmp_path / "a.amf")})
    ifc = await tools["export_ifc"]({"file_path": str(tmp_path / "a.ifc")})
    vda = await tools["export_vda"]({"file_path": str(tmp_path / "a.vda")})
    wrong = await tools["export_amf"]({"file_path": str(tmp_path / "a.obj")})

    assert sat["message"].startswith("Exported ACIS 33.0.1 (")
    assert amf["message"].startswith(
        "Exported AMF: 12 triangles, box [60.0, 40.0, 10.0] mm"
    )
    assert ifc["message"].startswith("Exported IFC (IFC2X3, ")
    assert vda["message"].startswith("Exported VDA-FS 2.0 (")
    assert wrong["status"] == "error" and wrong["error_type"] == "invalid_input"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fmt,suffix",
    [
        ("step", "stp"),
        ("iges", "igs"),
        ("stl", "stl"),
        ("parasolid", "x_b"),
        ("3mf", "3mf"),
        ("sat", "sat"),
        ("amf", "amf"),
        ("ifc", "ifc"),
        ("vda", "vda"),
    ],
)
async def test_export_selection(
    mcp_server, mock_adapter, mock_config, tmp_path, fmt, suffix, monkeypatch
):
    tools = await _tools(mcp_server, mock_adapter, mock_config)
    await mock_adapter.create_part()
    monkeypatch.setattr(
        "solidworks_mcp.adapters.mock_adapter.asyncio.sleep", AsyncMock()
    )
    export = tools["export_" + fmt]
    args = {"file_path": str(tmp_path / ("out." + suffix))}
    mock_adapter._selection[:] = ["A", "B"]
    kept = await export({**args, "selected_only": True})
    assert kept["selection_count"] == 2, kept
    assert mock_adapter._selection == ["A", "B"]
    whole = await export(args)
    assert whole["selection_cleared"] == 2, whole
    assert mock_adapter._selection == []
    assert (await export(args))["selection_cleared"] == 0
    empty = await export({**args, "selected_only": True})
    assert empty["error_type"] == "invalid_input", empty


@pytest.mark.asyncio
async def test_save_model_extensions(mcp_server, mock_adapter, mock_config, tmp_path):
    from solidworks_mcp.tools.file_management import register_file_management_tools

    await register_file_management_tools(mcp_server, mock_adapter, mock_config)
    tools = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    mock_adapter._selection.append("Body")
    args = {"file_path": str(tmp_path / "out.STP")}
    kept = await tools["save_file"]({**args, "selected_only": True})
    assert kept["selection_count"] == 1, kept
    whole = await tools["save_as"](args)
    assert whole["selection_cleared"] == 1, whole
