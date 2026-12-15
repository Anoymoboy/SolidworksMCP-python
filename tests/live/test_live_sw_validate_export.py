"""Check neutral geometry through the registered tools on SOLIDWORKS."""

import math

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.test_live_sw_export_formats import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_validate_export(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Top")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.add_circle(20, 15, 5)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    before = await adapter.list_open_documents()
    assert before.is_success and before.data
    windows = {(d["title"], d["is_active"]) for d in before.data}
    volume = (40 * 30 - math.pi * 5**2) * 20
    # The triangles approximate the round hole with straight chords.
    for ext, tolerance in (("step", 0.5), ("stl", 2.0)):
        path = str(tmp_path / f"drilled.{ext}")
        scratch.written_files.append(path)
        made = await _call(tools[f"export_{ext}"], {"file_path": path}, f"export {ext}")
        assert made["status"] == "success", made
        args = {"file_path": path}
        if ext == "stl":
            args["volume_tolerance_pct"] = tolerance
        result = await _call(tools["validate_export"], args, f"validate {ext}")
        assert result["status"] == "success" and result["data"]["matches"], result
        data = result["data"]
        assert data["volume_mm3"] == pytest.approx(volume, rel=tolerance / 100)
        assert data["expected_volume_mm3"] == pytest.approx(volume, rel=0.001)
        assert data["volume_error_pct"] <= tolerance
        if ext == "step":
            assert data["solid_bodies"] == 1 and data["surface_bodies"] == 0
            wrong = await _call(
                tools["validate_export"],
                {"file_path": path, "expected": {"volume_mm3": volume * 2}},
                "wrong volume",
            )
            assert wrong["status"] == "success" and not wrong["data"]["matches"]
            assert any("measured" in p for p in wrong["data"]["problems"])
        else:
            assert data["triangle_count"] > 0
        after = await adapter.list_open_documents()
        assert (
            after.is_success
            and {(d["title"], d["is_active"]) for d in after.data} == windows
        )
