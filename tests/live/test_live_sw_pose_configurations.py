r"""Assembly configurations that reopen in their saved poses, on real SolidWorks.

Three 40 x 30 x 20 mm blocks go into an assembly: the first fixed, the
second held 30 mm from it by a distance mate, the third free. Through MCP,
as an agent calls it:

- ``add_configuration`` adds ``PoseB``; ``edit_mate`` with
  ``configurations: this`` sets the distance to 60 mm there only;
- ``set_component_transform`` moves the free block 300 mm up in ``PoseB``;
- ``verify_configuration_poses`` refuses before the assembly is saved
  (``invalid_input``), then saves, closes and reopens it: every component
  of both configurations is back where it was (``all_match``), the mated
  block 30 mm away in ``Default`` and 60 mm in ``PoseB``;
- a flip limited to one configuration is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_pose_configurations.py::test_poses_survive_a_reopen

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_run_gaps import _ok, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_poses_survive_a_reopen(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    part = str(tmp_path / "pose_block.SLDPRT")
    assembly = str(tmp_path / "pose_arm.SLDASM")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(part)).is_success
    scratch.written_files.append(part)
    assert (await adapter.create_assembly()).is_success
    for z in (0.0, 0.06, 0.12):
        assert (await adapter.insert_component(part, 0.0, 0.0, z)).is_success
    tools = await _tools(adapter)
    names = (await adapter.list_components()).data[:3]

    mate = await _ok(
        tools["add_mate"],
        {
            "component_a": names[0],
            "component_b": names[1],
            "mate_type": "distance",
            "distance": 30,
        },
        "distance mate",
    )
    mated = mate["mate"]["moved_components"][0]
    first = next(n for n in mate["mate"]["components"] if n != mated)
    free = next(n for n in names if n not in (first, mated))
    unsaved = await tools["verify_configuration_poses"]()
    evidence("check before saving", unsaved)
    assert unsaved["status"] == "error" and unsaved["error_type"] == "invalid_input"

    await _ok(tools["add_configuration"], {"name": "PoseB"}, "add PoseB")
    edited = await _ok(
        tools["edit_mate"],
        {"name": "Distance1", "distance_mm": 60, "configurations": "this"},
        "distance 60 mm in PoseB only",
    )
    assert edited["data"]["values"] == {"PoseB": 60.0}
    await _ok(
        tools["set_component_transform"],
        {"component": free, "position": [0, 300, 0]},
        "move the free block in PoseB",
    )
    flip = await tools["edit_mate"](
        {"name": "Distance1", "flip": True, "configurations": "this"}
    )
    evidence("flip in one configuration", flip)
    assert flip["status"] == "error" and flip["error_type"] == "invalid_input"

    await _ok(tools["save_file"], {"file_path": assembly}, "save the assembly")
    scratch.written_files.append(assembly)
    checked = await _ok(tools["verify_configuration_poses"], None, "reopen and compare")

    data = checked["data"]
    assert data["all_match"] is True, data["changed"]
    assert data["configurations"] == ["Default", "PoseB"]
    assert data["active"] == "PoseB"
    for config, gap in (("Default", 30.0), ("PoseB", 60.0)):
        pose = data["poses"][config]
        z = pose[first]["origin_mm"][2] - pose[mated]["origin_mm"][2]
        evidence(f"{config} mate gap", {"gap_mm": abs(z), "hand_mm": gap})
        assert abs(z) == pytest.approx(gap, abs=0.01)
    lifted = data["poses"]["PoseB"][free]["origin_mm"][1]
    resting = data["poses"]["Default"][free]["origin_mm"][1]
    evidence("free block height", {"PoseB": lifted, "Default": resting})
    assert lifted - resting == pytest.approx(300.0, abs=0.01)
