"""Check neutral geometry through the registered tools on SOLIDWORKS."""

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.test_live_sw_export_formats import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_import_bodies(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    # Equal volumes make the expected result independent of STEP body ordering.
    for x in (0, 40):
        assert (await adapter.create_sketch("Front")).is_success
        assert (await adapter.add_rectangle(x, 0, x + 20, 10)).is_success
        assert (await adapter.exit_sketch()).is_success
        result = await adapter.create_extrusion(
            ExtrusionParameters(depth=5, merge_result=False)
        )
        assert result.is_success, result.error
    path = str(tmp_path / "pair.step")
    scratch.written_files.append(path)
    # With a body still selected after the extrude, SOLIDWORKS exports only
    # the selected body.
    cleared = await tools["clear_selection"]()
    assert cleared["selection_count"] == 0, cleared
    made = await _call(tools["export_step"], {"file_path": path}, "export two blocks")
    assert made["status"] == "success", made
    assert (await adapter.close_model(False)).is_success
    for count in (2, 1):
        args = {"file_path": path}
        if count == 1:
            args["bodies"] = [1]
        result = await _call(tools["import_model"], args, f"keep {count}")
        assert result["status"] == "success", result
        data = result["data"]
        assert data["solid_bodies"] == count and data["surface_bodies"] == 0
        assert data["volume_mm3"] == pytest.approx(1000 * count, rel=0.001)
        assert (await adapter.close_model(False)).is_success
