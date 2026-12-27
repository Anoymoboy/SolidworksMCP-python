"""The reference tools on the mock adapter."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from solidworks_mcp.tools.file_management import (
    ListReferencesInput,
    ReplaceReferenceInput,
    register_file_management_tools,
)


def test_inputs_validate() -> None:
    assert ListReferencesInput(document_path="C:\\w\\a.SLDASM").all_levels is False
    with pytest.raises(ValueError):
        ListReferencesInput(document_path="a.SLDASM")
    with pytest.raises(ValueError):
        ReplaceReferenceInput(
            document_path="C:\\w\\a.SLDASM",
            old_reference="C:\\w\\o.SLDPRT",
            new_reference="C:\\w\\n.step",
        )


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config, tmp_path: Path) -> None:  # noqa: ANN001
    await register_file_management_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    asm, plate = tmp_path / "asm.SLDASM", tmp_path / "plate.SLDPRT"
    asm.write_text("x")
    plate.write_text("x")
    block = str(tmp_path / "block.SLDPRT")
    mock_adapter._mock_references[str(asm)] = [block, str(plate)]

    listed = await tools["list_references"]({"document_path": str(asm)})
    fixed = await tools["replace_reference"](
        {"document_path": str(asm), "old_reference": block, "new_reference": str(plate)}
    )
    clean = await tools["list_references"]({"document_path": str(asm)})
    unknown = await tools["replace_reference"](
        {"document_path": str(asm), "old_reference": block, "new_reference": str(plate)}
    )

    assert listed["message"] == f"2 reference(s), 1 missing: {block}"
    assert fixed["message"] == f"Replaced {block} with {plate} in {asm}"
    assert clean["message"] == "2 reference(s), 0 missing"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"


@pytest.mark.asyncio
async def test_batch_and_silent_save(
    mcp_server: Any, mock_config: Any, tmp_path: Path
) -> None:
    from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await register_file_management_tools(mcp_server, adapter, mock_config)
    tools = {t.name: t.fn for t in await mcp_server.list_tools()}
    asm, part, old = [
        str(tmp_path / name) for name in ("asm.SLDASM", "part.SLDPRT", "old.SLDPRT")
    ]
    Path(asm).touch()
    Path(part).touch()
    adapter._mock_references[asm] = [old, old]
    batch = tools["replace_references"]
    invalid = await batch({"document_path": asm})
    assert invalid["error_type"] == "invalid_input"
    result = await batch(
        {"document_path": asm, "replacements": [{"old": old, "new": part}]}
    )
    assert result["data"]["replaced"] == 1 and adapter._mock_references[asm] == [
        part,
        part,
    ]
    save = tools["save_assembly"]
    assert (await save({"save_references": True, "include_references": True}))[
        "status"
    ] == "error"
    assert (await save({"save_references": True}))["status"] == "error"
    loaded = (await adapter.open_model(part)).data
    await adapter.set_dimension("D1@Boss-Extrude1", 25)
    assert loaded.properties["modified"]
    await adapter.save_file()
    assert not loaded.properties["modified"]
    await adapter.set_dimension("D1@Boss-Extrude1", 26)
    await adapter.open_model(asm)
    await adapter.insert_component(part)
    result = await save({"save_references": True})
    assert result["saved_documents"] == [asm, part]
    assert not loaded.properties["modified"]
    result = await save(
        {"save_references": True, "file_path": str(tmp_path / "copy.sldasm")}
    )
    assert result["saved_documents"] == [result["file_path"]]


@pytest.mark.asyncio
async def test_a_network_path_is_listed_but_not_looked_up(
    mcp_server: Any, mock_adapter: Any, mock_config: Any, tmp_path: Path
) -> None:
    await register_file_management_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    asm = tmp_path / "asm.SLDASM"
    asm.write_text("x")
    remote = "\\\\attacker.example\\s\\part.SLDPRT"
    mock_adapter._mock_references[str(asm)] = [remote]

    listed = await tools["list_references"]({"document_path": str(asm)})

    assert listed["message"] == (
        "1 reference(s), 0 missing; 1 on another computer, not looked up"
    )
    assert listed["data"]["references"][0]["missing"] is None
