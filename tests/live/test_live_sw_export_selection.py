"""Round-trip whole and selected STEP exports immediately after an extrude."""

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.test_live_sw_export_formats import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_export_selection(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    # Rebuild the same part to get the extrude selection again after the
    # whole-model export clears it. select_feature cannot select a solid body.
    for selected_only, bodies in ((False, 2), (True, 1)):
        path = str(tmp_path / f"blocks_{bodies}.step")
        scratch.written_files.append(path)
        args = {"file_path": path}
        if selected_only:
            args["selected_only"] = True

        assert (await adapter.create_part(template=_part_template())).is_success
        for x in (0, 40):
            assert (await adapter.create_sketch("Front")).is_success
            assert (await adapter.add_rectangle(x, 0, x + 20, 10)).is_success
            assert (await adapter.exit_sketch()).is_success
            made = await adapter.create_extrusion(
                ExtrusionParameters(depth=5, merge_result=False)
            )
            assert made.is_success, made.error

        saved = await _call(tools["export_step"], args, f"export {bodies} bodies")
        assert saved["status"] == "success", saved
        assert (
            saved["selection_count" if selected_only else "selection_cleared"] == 1
        ), saved
        assert (await adapter.close_model(False)).is_success

        back = await _call(
            tools["import_model"], {"file_path": path}, f"read {bodies} bodies"
        )
        assert back["status"] == "success", back
        assert back["data"]["solid_body_count"] == bodies, back
        assert back["data"]["volume_mm3"] == pytest.approx(1000 * bodies, rel=0.001)
        assert (await adapter.close_model(False)).is_success
