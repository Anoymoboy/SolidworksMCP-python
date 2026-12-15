"""The equation tools on the mock adapter (add-configurations-equations, phase B)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.configurations import (
    AddEquationInput,
    EditEquationInput,
    EquationTargetInput,
    register_configuration_tools,
)

WIDTH = '"Width" = 60'
DRIVER = '"D1@Sketch1" = "Width"'


def test_inputs_validate() -> None:
    assert AddEquationInput(equation=f" {WIDTH} ").equation == WIDTH
    assert EquationTargetInput(name=" Width ").name == "Width"
    edit = EditEquationInput(equation='"Width" = 80', index=0)
    assert (edit.index, edit.name, edit.equation) == (0, None, '"Width" = 80')
    for model, kwargs in (
        (AddEquationInput, {"equation": "Width = 60"}),
        (EquationTargetInput, {}),
        (EquationTargetInput, {"index": 0, "name": "Width"}),
        (EditEquationInput, {"equation": "nope", "index": 0}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_configuration_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    added = await tools["add_equation"]({"equation": WIDTH})
    await tools["add_equation"]({"equation": DRIVER})
    bad = await tools["add_equation"]({"equation": '"D9@Nothing" = 5'})
    again = await tools["add_equation"]({"equation": '"Width" = 1'})
    edited = await tools["edit_equation"]({"equation": '"Width" = 80', "name": "Width"})
    missing = await tools["edit_equation"]({"equation": '"Width" = 1', "index": 7})
    listed = await tools["list_equations"]()
    used = await tools["delete_equation"]({"name": "Width"})
    deleted = await tools["delete_equation"]({"name": "D1@Sketch1"})

    assert added["message"] == 'Added "Width" = 60 (value 60.0)'
    assert bad["status"] == "error" and bad["error_type"] == "operation_failed"
    assert "list_model_dimensions" in bad["hint"]
    assert again["error_type"] == "invalid_input"
    assert edited["message"] == 'Changed "Width" = 60 to "Width" = 80 (value 80.0)'
    assert missing["error_type"] == "not_found" and "list_equations" in missing["hint"]
    assert listed["message"] == "The part has 2 equations"
    assert [r["value"] for r in listed["data"]["equations"]] == [80.0, 80.0]
    assert used["error_type"] == "invalid_input"
    assert deleted["message"] == 'Deleted "D1@Sketch1" = "Width"; 1 equations left'


def test_link_input_validates(tmp_path) -> None:  # noqa: ANN001
    from solidworks_mcp.tools.configurations import LinkEquationFileInput

    file = tmp_path / "sizes.txt"
    file.write_text('"Width"= 70\n', encoding="utf-8")
    assert LinkEquationFileInput(file_path=str(file)).file_path == str(file.resolve())
    assert LinkEquationFileInput(link=False).file_path is None
    with pytest.raises(ValueError):
        LinkEquationFileInput(file_path=str(tmp_path / "a.csv"))


@pytest.mark.asyncio
async def test_the_link_tool(mcp_server, mock_adapter, mock_config, tmp_path) -> None:  # noqa: ANN001
    await register_configuration_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await tools["add_equation"]({"equation": WIDTH})
    file = tmp_path / "sizes.txt"
    file.write_text('"Width"= 70\n"D9@Nothing"= 1\n', encoding="utf-8")
    clean = tmp_path / "clean.txt"
    clean.write_text('"Width"= 75\n', encoding="utf-8")

    linked = await tools["link_equation_file"]({"file_path": str(file)})
    tidy = await tools["link_equation_file"]({"file_path": str(clean)})
    unlinked = await tools["link_equation_file"]({"link": False})
    nothing = await tools["link_equation_file"]({"link": False})
    missing = await tools["link_equation_file"]({"file_path": str(tmp_path / "x.txt")})

    assert linked["message"] == (
        f"Linked the equations to {file.resolve()}: 2 from the file, 1 in the "
        "part; not taken: D9@Nothing"
    )
    assert tidy["message"].endswith("1 from the file, 1 in the part")
    assert unlinked["message"] == f"Unlinked the equations from {clean.resolve()}"
    assert nothing["message"] == "Unlinked the equations from no file"
    assert missing["status"] == "error" and missing["error_type"] == "invalid_input"
