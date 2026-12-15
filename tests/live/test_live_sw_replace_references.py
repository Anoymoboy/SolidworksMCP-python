"""Repoint repeated components in a closed assembly and reopen it."""

from collections import Counter
from pathlib import Path
from shutil import copy2
from typing import Any

import pytest

from tests.live.test_live_sw_component_mass import _part
from tests.live.test_live_sw_references import _close, _tools
from tests.live.test_live_sw_surface_finish import _call


@pytest.mark.asyncio
async def test_move_two_parts(scratch: Any, tmp_path: Path) -> None:
    from solidworks_mcp.adapters.solidworks.io import _component_pairs, _sw_type_info

    adapter = scratch.adapter
    tools = await _tools(adapter)
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    a, b = src / "A.SLDPRT", src / "B.SLDPRT"
    asm = str(tmp_path / "batch_refs.SLDASM")
    for part in (a, b):
        await _part(scratch, str(part), 40, 30, 20)
    assert (await adapter.create_assembly()).is_success
    for index, part in enumerate((a, a, b)):
        assert (
            await adapter.insert_component(str(part), index * 60.0, 0.0, 0.0)
        ).is_success
    assert (await adapter.save_file(asm)).is_success
    scratch.written_files.append(asm)
    closed = adapter._handle_com_operation(
        "close_batch_files", lambda: _close(adapter, "batch_refs", "A", "B")
    )
    assert closed.is_success, closed.error
    request = {"document_path": asm, "folder_map": {str(src): str(dst)}}
    copy2(a, dst)
    before = Path(asm).read_bytes()
    invalid = await _call(tools["replace_references"], request, "missing B")
    assert invalid["status"] == "error" and "b.sldprt" in invalid["message"].lower()
    assert Path(asm).read_bytes() == before
    copy2(b, dst)
    result = await _call(tools["replace_references"], request, "move A and B")
    assert result["status"] == "success" and not result["data"]["masked_by_open"]
    listed = await _call(
        tools["list_references"], {"document_path": asm}, "stored paths"
    )
    assert {Path(row["path"]) for row in listed["data"]["references"]} == {
        dst / a.name,
        dst / b.name,
    }
    assert not listed["data"]["missing"]
    # Dependencies can be unique by file. Count actual component instances too.
    assert (await adapter.open_model(asm)).is_success

    def paths() -> list[Path]:
        model = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
        return [
            Path(_sw_type_info.flagged(c, "IComponent2").GetPathName())
            for _, c in _component_pairs(adapter, model)
        ]

    actual = adapter._handle_com_operation("verify_instances", paths)
    assert actual.is_success, actual.error
    assert Counter(actual.data) == Counter({dst / a.name: 2, dst / b.name: 1})
