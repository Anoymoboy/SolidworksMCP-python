"""The import_model tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.file_management import (
    ImportModelInput,
    register_file_management_tools,
)


def test_inputs_validate() -> None:
    checked = ImportModelInput(file_path=" C:/a/b.IGES ", save_as=" C:/a/b.sldprt ")
    assert (checked.file_path, checked.save_as) == ("C:/a/b.IGES", "C:/a/b.sldprt")
    for kwargs in (
        {"file_path": "C:/a/b.sldprt"},
        {"file_path": "C:/a/b.step", "save_as": "C:/a/b.step"},
    ):
        with pytest.raises(ValueError):
            ImportModelInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config, tmp_path: Any) -> None:  # noqa: ANN001
    await register_file_management_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    step = tmp_path / "bracket.step"
    step.write_text("ISO-10303-21;")

    plain = await tools["import_model"]({"file_path": str(step)})
    saved = await tools["import_model"](
        {"file_path": str(step), "save_as": str(tmp_path / "bracket.sldprt")}
    )
    missing = await tools["import_model"]({"file_path": str(tmp_path / "gone.step")})

    kept = await tools["import_model"]({"file_path": str(step), "bodies": [1]})
    assert kept["data"]["body_names"] == ["Body1"]
    missing_body = await tools["import_model"]({"file_path": str(step), "bodies": [2]})
    assert missing_body["error_type"] == "invalid_input"
    assert plain["message"] == (
        "Imported STEP as a part (1 body(ies), 24000.0 mm³, box [60.0, 40.0, 10.0] mm)"
    )
    assert saved["message"].endswith("bracket.sldprt")
    assert missing["status"] == "error" and missing["error_type"] == "not_found"


@pytest.mark.asyncio
async def test_the_dxf_tool(
    mcp_server, mock_adapter, mock_config, tmp_path: Any
) -> None:  # noqa: ANN001
    from solidworks_mcp.tools.file_management import ImportDxfInput

    await register_file_management_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    dxf = tmp_path / "plate.dxf"
    dxf.write_text("0\nSECTION\n")

    plain = await tools["import_dxf"]({"file_path": str(dxf)})
    saved = await tools["import_dxf"](
        {"file_path": str(dxf), "unit": "IN", "save_as": str(tmp_path / "p.sldprt")}
    )
    missing = await tools["import_dxf"]({"file_path": str(tmp_path / "gone.dxf")})

    assert (
        plain["message"]
        == "Imported DXF into sketch Model: 5 segments, [60.0, 40.0] mm"
    )
    assert saved["data"]["unit"] == "in" and saved["message"].endswith("p.sldprt")
    assert missing["status"] == "error" and missing["error_type"] == "not_found"
    with pytest.raises(ValueError):
        ImportDxfInput(file_path="a.dxf", unit="yd")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "name"), [("import_model", "b.step"), ("import_dxf", "b.dxf")]
)
async def test_save_as_does_not_replace_a_part_unasked(
    mcp_server: Any,
    mock_adapter: Any,
    mock_config: Any,
    tmp_path: Any,
    tool: str,
    name: str,
) -> None:
    await register_file_management_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    source, mine = tmp_path / name, tmp_path / "mine.sldprt"
    source.write_text("data")
    mine.write_bytes(b"mine")
    args = {"file_path": str(source), "save_as": str(mine)}

    refused = await tools[tool](args)
    nothing_open = not (await mock_adapter.get_model_info()).is_success
    allowed = await tools[tool]({**args, "overwrite": True})

    assert refused["error_type"] == "invalid_input" and nothing_open
    assert "overwrite=False" in refused["message"]
    assert allowed["status"] == "success"
