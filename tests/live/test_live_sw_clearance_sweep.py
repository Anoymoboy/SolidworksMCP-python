"""Measure two facing block surfaces through MCP and sweep through contact."""

from __future__ import annotations

import math

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_run_gaps import _ok, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_clearance_sweep(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    path = str(tmp_path / "clearance_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_assembly()).is_success
    names = []
    for z in (0, 50):
        inserted = await adapter.insert_component(path, 0, 0, z)
        assert inserted.is_success, inserted.error
        names.append(inserted.data["component"])
    a, b = names
    tools = await _tools(adapter)
    pair = {"component_a": a, "component_b": b}
    await _ok(
        tools["add_mate"],
        {
            **pair,
            "mate_type": "distance",
            "distance": 30,
            "alignment": "anti_aligned",
            "face_a": [10, 10, 20],
            "face_b": [10, 10, 0],
        },
        "mate the facing surfaces",
    )
    before = (await _ok(tools["list_mates"], None, "original mate"))["data"]["mates"][0]
    gap = (await _ok(tools["measure_clearance"], pair, "initial gap"))["data"]
    assert gap["clearance_mm"] == pytest.approx(30, abs=0.01)
    assert math.dist(gap["point_a_mm"], gap["point_b_mm"]) == pytest.approx(
        30, abs=0.01
    )
    request = {
        "name": before["name"],
        "start": 30,
        "end": -10,
        "steps": 5,
        "clearance_pairs": [names],
    }
    reply = await tools["sweep_mate"](request)
    evidence("signed sweep", reply)
    expected = [30, 20, 10, 0, 0]
    if reply["status"] == "error":
        assert "Mate sweep failed at -10" in reply["message"], reply
        assert "restoration failed" not in reply["message"]
        restored = (await _ok(tools["list_mates"], None, "after negative refusal"))[
            "data"
        ]["mates"][0]
        assert restored == before
        reply = await _ok(
            tools["sweep_mate"], {**request, "end": 0, "steps": 4}, "sweep to contact"
        )
        expected = [30, 20, 10, 0]
    data = reply["data"]
    gaps = [step["clearances"][0] for step in data["steps"]]
    assert [g["clearance_mm"] for g in gaps] == pytest.approx(expected, abs=0.01)
    assert gaps[3]["touching_or_overlapping"]
    assert data["first_collision"] == pytest.approx(0, abs=0.01)
    assert data["worst"]["clearance_mm"] == pytest.approx(0, abs=0.01)
    assert data["restored"] and data["restored_value"] == pytest.approx(30, abs=0.01)
    after = (await _ok(tools["list_mates"], None, "restored mate"))["data"]["mates"][0]
    assert after == before
    final = await _ok(tools["measure_clearance"], pair, "restored gap")
    assert final["data"]["clearance_mm"] == pytest.approx(30, abs=0.01)
