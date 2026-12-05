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

    assert plain["message"] == (
        "Imported STEP as a part (1 body(ies), 24000.0 mm³, box [60.0, 40.0, 10.0] mm)"
    )
    assert saved["message"].endswith("bracket.sldprt")
    assert missing["status"] == "error" and missing["error_type"] == "not_found"
