"""Save a changed component and assembly silently and verify both flags."""

from pathlib import Path
from typing import Any

import pytest

from tests.live.test_live_sw_component_mass import _part
from tests.live.test_live_sw_references import _tools
from tests.live.test_live_sw_surface_finish import _call


@pytest.mark.asyncio
async def test_save_changed_part(scratch: Any, tmp_path: Path) -> None:
    from solidworks_mcp.adapters.solidworks.com_utils import flag
    from solidworks_mcp.adapters.solidworks.io import _component_pairs, _sw_type_info

    adapter = scratch.adapter
    tools = await _tools(adapter)
    part = tmp_path / "save_ref_block.SLDPRT"
    asm = str(tmp_path / "save_ref_asm.SLDASM")
    await _part(scratch, str(part), 40, 30, 20)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(str(part), 0.0, 0.0, 0.0)).is_success
    assert (await adapter.save_file(asm)).is_success
    scratch.written_files.append(asm)
    before = part.stat().st_mtime_ns

    def flags(edit: bool) -> tuple[bool, bool]:
        assembly = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
        component = _component_pairs(adapter, assembly)[0][1]
        flag(adapter, component, "GetModelDoc2")
        block = component.GetModelDoc2()
        flag(adapter, block, "GetSaveFlag", "Parameter")
        flag(adapter, assembly, "GetSaveFlag", "SetSaveFlag")
        if edit:
            dimension = block.Parameter("D1@Boss-Extrude1")
            dimension.SystemValue = 0.025
            block.ForceRebuild3(False)
            assembly.ForceRebuild3(False)
            assembly.SetSaveFlag()
        return bool(assembly.GetSaveFlag()), bool(block.GetSaveFlag())

    edited = adapter._handle_com_operation("edit_component", lambda: flags(True))
    assert edited.data == (True, True), edited.error
    result = await _call(tools["save_assembly"], {"save_references": True}, "save both")
    assert result["status"] == "success", result
    assert set(map(Path, result["saved_documents"])) == {Path(asm), part}
    clean = adapter._handle_com_operation("verify_flags", lambda: flags(False))
    assert clean.data == (False, False), clean.error
    assert part.stat().st_mtime_ns > before
