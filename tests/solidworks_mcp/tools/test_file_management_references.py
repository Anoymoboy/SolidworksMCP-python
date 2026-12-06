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
