"""A face picked in an assembly names the component it sits on."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_selected_face_names_its_component(scratch, tmp_path):
    adapter = scratch.adapter
    block = str(tmp_path / "selection_block.SLDPRT")
    assembly = str(tmp_path / "selection.SLDASM")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Top")).is_success
    assert (await adapter.add_rectangle(-50, -50, 50, 50)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=60))).is_success
    scratch.written_files.append(block)
    assert (await adapter.save_file(block)).is_success

    assert (await adapter.create_assembly()).is_success
    scratch.written_files.append(assembly)
    assert (await adapter.save_file(assembly)).is_success
    # AddComponent4 centres the block's bounding box on the origin: y -30..30 mm.
    assert (await adapter.insert_component(block, 0, 0, 0)).is_success
    (name,) = (await adapter.list_components()).data

    def _pick_top_face():
        import pythoncom
        import win32com.client

        model = adapter.currentModel
        model.ForceRebuild3(True)
        model.ClearSelection2(True)
        return model.Extension.SelectByID2(
            "",
            "FACE",
            0.04,
            0.03,
            0.04,
            False,
            0,
            win32com.client.VARIANT(pythoncom.VT_DISPATCH, None),
            0,
        )

    picked = adapter._handle_com_operation("pick_top_face", _pick_top_face)
    assert picked.is_success and picked.data, picked
    selected = await adapter.get_selected_entities()
    evidence("selected face in an assembly", selected.data)
    assert selected.is_success, selected.error
    (face,) = selected.data
    assert face["type"] == "FACE"
    assert face["component"] == name
    assert face["area_mm2"] == pytest.approx(10000, abs=1)
