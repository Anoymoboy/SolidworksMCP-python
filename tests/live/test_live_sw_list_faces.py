"""list_faces (add-list-faces), checked on real SolidWorks.

A 60 x 10 x 40 mm plate (sketched on Top) with two 8 mm through holes, a
12 mm boss underneath and a 1 mm x 45 deg countersink on one hole, then:

- the faces are classified (planes, two internal cylinders in one group,
  the external boss, a 45 deg cone, ring faces with two or more loops);
- every ``point_on_face_mm`` selects the same face through
  ``select_face_edges``;
- ``face_id`` is the same on a second call and after a rebuild, resolves to
  that face, and fails cleanly once the countersink is deleted;
- the user's selection is untouched;
- a ~100-face part is listed in reasonable time.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_list_faces.py::test_list_faces_on_a_plate_with_holes_a_boss_and_a_countersink

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``). Developed on SOLIDWORKS 2025 (33.5.0).
"""

from __future__ import annotations

import glob
import os
import time
from typing import Any

import pytest

from tests.live.evidence import evidence

_HOLE_R, _BOSS_R, _CHAMFER = 4.0, 6.0, 1.0


def _part_template() -> str | None:
    """An explicit part template, for installs whose default is unset.

    ``SOLIDWORKS_MCP_PART_TEMPLATE`` wins; otherwise the newest installed
    ``Part.PRTDOT``. ``None`` lets SolidWorks use its own default.
    """
    explicit = os.environ.get("SOLIDWORKS_MCP_PART_TEMPLATE")
    if explicit:
        return explicit
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools

    mcp = FastMCP("list-faces-live")
    await register_modeling_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _new_part(adapter: Any) -> None:
    result = await adapter.create_part(template=_part_template())
    assert result.is_success, result.error


async def _plate(adapter: Any) -> None:
    """Plate with two holes in its profile, then a boss extruded downwards."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    await _new_part(adapter)
    assert (await adapter.create_sketch("Top")).is_success
    assert (await adapter.add_rectangle(0.0, 0.0, 60.0, 40.0)).is_success
    assert (await adapter.add_circle(15.0, 20.0, _HOLE_R)).is_success
    assert (await adapter.add_circle(45.0, 20.0, _HOLE_R)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10.0))).is_success
    assert (await adapter.create_sketch("Top")).is_success
    assert (await adapter.add_circle(30.0, 20.0, _BOSS_R)).is_success
    assert (await adapter.exit_sketch()).is_success
    boss = ExtrusionParameters(depth=10.0, reverse_direction=True)
    assert (await adapter.create_extrusion(boss)).is_success


def _sel_count(adapter: Any) -> int:
    from solidworks_mcp.adapters import sw_type_info

    mgr = adapter.currentModel.SelectionManager
    sw_type_info.flag_members(mgr, "GetSelectedObjectCount2")
    return int(mgr.GetSelectedObjectCount2(-1))


def _box_centre(face: dict[str, Any]) -> list[float]:
    box = face["box_mm"]
    return [(a + b) / 2 for a, b in zip(box["min"], box["max"], strict=True)]


@pytest.mark.asyncio
async def test_list_faces_on_a_plate_with_holes_a_boss_and_a_countersink(scratch):
    adapter = scratch.adapter
    await _plate(adapter)
    tools = await _tools(adapter)
    list_faces = tools["list_faces"]

    # countersink the hole with the larger X: a rim point from list_faces itself
    holes = (await list_faces({"surface_type": ["cylinder"]}))["data"]["faces"]
    hole = max(
        (f for f in holes if f["convexity"] == "internal"),
        key=lambda f: f["axis_point_mm"][0],
    )
    top_y = max(f["box_mm"]["max"][1] for f in holes)
    rim_m = [
        (hole["axis_point_mm"][0] + _HOLE_R) / 1000,
        top_y / 1000,
        hole["axis_point_mm"][2] / 1000,
    ]
    chamfer = await tools["add_chamfer"](
        {"distance": _CHAMFER, "edge_names": [",".join(f"{c:.6f}" for c in rim_m)]}
    )
    evidence("add_chamfer on the hole rim", chamfer)
    assert chamfer["status"] == "success", chamfer

    # the user's selection survives a listing
    assert (await tools["select_feature"]({"feature_name": "Boss-Extrude1"}))[
        "status"
    ] == "success"
    before = _sel_count(adapter)
    started = time.perf_counter()
    listed = await list_faces()
    elapsed = time.perf_counter() - started
    evidence("list_faces", listed)
    assert listed["status"] == "success", listed
    assert _sel_count(adapter) == before == 1

    data = listed["data"]
    faces = data["faces"]
    kinds = [f["surface"] for f in faces]
    evidence("surfaces", {"kinds": kinds, "seconds": round(elapsed, 2)})
    assert kinds.count("plane") >= 7  # top, bottom, 4 sides, boss end
    cylinders = [f for f in faces if f["surface"] == "cylinder"]
    internal = [f for f in cylinders if f["convexity"] == "internal"]
    external = [f for f in cylinders if f["convexity"] == "external"]
    assert [round(f["radius_mm"], 3) for f in internal] == [_HOLE_R, _HOLE_R]
    assert [round(f["radius_mm"], 3) for f in external] == [_BOSS_R]
    for f in cylinders:
        assert [abs(c) for c in f["axis"]] == pytest.approx([0, 1, 0], abs=1e-6)
    cones = [f for f in faces if f["surface"] == "cone"]
    assert len(cones) == 1
    assert cones[0]["half_angle_deg"] == pytest.approx(45.0, abs=0.01)

    group = next(g for g in data["groups"] if g["surface"] == "cylinder")
    assert group["count"] == 2
    assert sorted(group["faces"]) == sorted(f["index"] for f in internal)
    assert group["description"].startswith("2 internal cylinders, radius 4 mm")

    rings = [f for f in faces if f["surface"] == "plane" and f["loop_count"] >= 2]
    assert len(rings) == 2  # top (two holes) and bottom (two holes + boss)
    for hole_face in internal:
        neighbours = {faces[i]["surface"] for i in hole_face["adjacent_faces"]}
        assert "plane" in neighbours
    assert all(f["point_source"] == "tessellation" for f in faces)

    # every reported point selects the same face
    for face in faces:
        picked = await tools["select_face_edges"]({"point": face["point_on_face_mm"]})
        assert picked["status"] == "success", (face["index"], picked)
        assert picked["data"]["face"]["center_mm"] == pytest.approx(
            _box_centre(face), abs=1e-3
        ), face["index"]

    # ids: stable across calls and a rebuild; resolvable; gone with the feature
    again = (await list_faces())["data"]["faces"]
    assert [f["face_id"] for f in again] == [f["face_id"] for f in faces]
    assert (await tools["rebuild_model"]({}))["status"] == "success"
    rebuilt = (await list_faces())["data"]["faces"]
    assert [f["face_id"] for f in rebuilt] == [f["face_id"] for f in faces]

    resolved = await adapter.resolve_face_id(cones[0]["face_id"])
    evidence("resolve_face_id (cone)", resolved.data)
    assert resolved.is_success and resolved.data["surface"] == "cone"

    deleted = await tools["delete_feature"]({"name": chamfer["chamfer"]["name"]})
    assert deleted["status"] == "success", deleted
    gone = await adapter.resolve_face_id(cones[0]["face_id"])
    evidence("resolve_face_id after deleting the countersink", gone.error)
    assert not gone.is_success
    assert "no longer exists" in (gone.error or "")


@pytest.mark.asyncio
async def test_list_faces_on_a_part_with_about_a_hundred_faces(scratch):
    """90 holes: 96 faces, listed in one call; the time is recorded."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    await _new_part(adapter)
    assert (await adapter.create_sketch("Top")).is_success
    assert (await adapter.add_rectangle(0.0, 0.0, 100.0, 90.0)).is_success
    for row in range(9):
        for col in range(10):
            ok = await adapter.add_circle(5.0 + 10.0 * col, 5.0 + 10.0 * row, 1.5)
            assert ok.is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=5.0))).is_success

    tools = await _tools(adapter)
    started = time.perf_counter()
    listed = await tools["list_faces"]()
    elapsed = time.perf_counter() - started
    data = listed["data"]
    evidence(
        "list_faces on 96 faces",
        {"face_count": data["face_count"], "seconds": round(elapsed, 2)},
    )
    assert data["face_count"] == 96 and not data["truncated"]
    holes = next(g for g in data["groups"] if g["surface"] == "cylinder")
    assert holes["count"] == 90
    assert elapsed < 120, f"list_faces took {elapsed:.1f} s on 96 faces"
