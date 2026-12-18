"""Shell, draft and rib (add-part-features), checked on real SolidWorks.

Blocks are built with the adapter's own tools; the features go through the
MCP tools as an agent would call them, and each volume is checked against a
hand value:

- a 50 x 40 x 30 mm block shelled 2 mm inward with its top removed keeps
  50·40·30 − 46·36·28 = 13 632 mm³ (0.5 %); a 15 mm wall is refused;
- a 40 x 40 x 20 mm block with its four sides drafted 5° about its bottom
  face, leaning in (`reverse`), becomes the frustum 20/3 (A1 + A2 +
  sqrt(A1 A2)) with A1 = 40², A2 = (40 − 2·20·tan 5°)², 29 282 mm³ (0.5 %);
- an L of two 5 mm plates gets a 3 mm rib from a line across the inside
  corner making a 20 x 20 mm triangle: +600 mm³ (2 %);
- a 100 x 40 x 5 mm plate with a 6 mm hole at (10, 20): 4 at 20 mm along
  the Right Plane's normal removes 3 more holes, 3·π·3²·5 = 424.1 mm³
  (0.5 %); a 4 x 2 grid along the bottom edge and the Top Plane 7 more;
  along an X axis that points -X the instances fall off the plate, so the
  pattern is refused and `reverse` makes it; an unknown seed is refused;
- a 60 x 40 x 20 mm block: a 10 mm hole through it removes π·5²·20 =
  1 570.8 mm³ and an M6 counterbore 1 073.50 mm³ (0.5 %); two M6 tapped
  holes 12 mm deep from one call (thread 10 mm by default) remove
  2 x 331.84 mm³ (1 %: each cut at the 6 mm thread to 10 mm, then the 5 mm
  tap drill and its point, as SOLIDWORKS cuts a tapped hole), sit exactly at
  their centres and carry cosmetic threads; an M7 and centres on two faces
  are refused;
- an M20 cosmetic thread 30 mm long on a 20 mm shaft's end: no volume
  change, the callout and length read back;
- two 20 mm cubes overlapping 10 mm, kept as separate bodies: `add` leaves
  one body of 12 000 mm³, `subtract` 4 000 mm³, `common` 4 000 mm³ (0.5 %);
  a 40 x 20 x 20 mm block across the Right Plane splits into two bodies of
  8 000 mm³; a plane that cuts nothing is refused (`feature_not_built`);
- a 40 x 40 x 30 mm block standing 20 mm above the origin: two M5 tapped
  holes in its side face, the face a vise jaw's plate screws go into, are
  made at their centres (the Hole Wizard made none there until the face was
  picked at the first centre).

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_part_features.py::test_shell_an_open_box

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools
    from solidworks_mcp.tools.part_features import register_part_feature_tools

    mcp = FastMCP("part-features-live")
    await register_modeling_tools(mcp, adapter, {})
    await register_part_feature_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _block(
    adapter: Any, plane: str, rect: tuple[float, ...], depth: float
) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_sketch(plane)).is_success
    assert (await adapter.add_rectangle(*rect)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=depth))
    assert made.is_success, made.error


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_shell_an_open_box(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Top", (-25, -20, 25, 20), 30)

    thick = await _call(
        tools["add_shell"],
        {"faces_to_remove": [[0.0, 30.0, 0.0]], "thickness_mm": 15},
        "add_shell 15 mm (refused)",
    )
    assert thick["status"] == "error" and "leaves no hollow" in thick["message"]

    shell = await _call(
        tools["add_shell"],
        {"faces_to_remove": [[0.0, 30.0, 0.0]], "thickness_mm": 2},
        "add_shell 2 mm, top open",
    )
    assert shell["status"] == "success", shell
    after = shell["data"]["change"]["volume_after_mm3"]
    evidence("shell vs hand", {"volume_mm3": after, "hand_mm3": 13632.0})
    assert after == pytest.approx(13632.0, rel=0.005)
    assert shell["measured_change"]["volume_after_mm3"] == pytest.approx(
        after, rel=1e-6
    )


@pytest.mark.asyncio
async def test_draft_a_block(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Top", (-20, -20, 20, 20), 20)

    draft = await _call(
        tools["add_draft"],
        {
            "faces": [
                [20.0, 10.0, 0.0],
                [-20.0, 10.0, 0.0],
                [0.0, 10.0, 20.0],
                [0.0, 10.0, -20.0],
            ],
            "neutral": [0.0, 0.0, 0.0],
            "angle_deg": 5,
            "reverse": True,
        },
        "add_draft 5 deg, leaning in",
    )
    assert draft["status"] == "success", draft
    top = 40 - 2 * 20 * math.tan(math.radians(5))
    hand = 20 / 3 * (1600 + top * top + 40 * top)
    after = draft["data"]["change"]["volume_after_mm3"]
    evidence("draft vs hand", {"volume_mm3": after, "hand_mm3": hand})
    assert draft["data"]["material"] == "removed"
    assert after == pytest.approx(hand, rel=0.005)


@pytest.mark.asyncio
async def test_rib_in_a_corner(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Front", (0, 0, 60, 5), 40)
    await _block(adapter, "Front", (0, 5, 5, 60), 40)
    plane = await adapter.create_reference_plane("Front Plane", offset=20)
    assert plane.is_success, plane.error
    assert (await adapter.create_sketch(plane.data["name"])).is_success
    assert (await adapter.add_line(5, 25, 25, 5)).is_success
    assert (await adapter.exit_sketch()).is_success

    rib = await _call(tools["add_rib"], {"thickness_mm": 3}, "add_rib 3 mm")
    assert rib["status"] == "success", rib
    delta = rib["data"]["change"]["volume_delta_mm3"]
    evidence("rib vs hand", {"delta_mm3": delta, "hand_mm3": 600.0})
    assert delta == pytest.approx(600.0, rel=0.02)


_HOLE_MM3 = math.pi * 3**2 * 5


async def _plate_with_hole(adapter: Any) -> str:
    """A 100 x 40 x 5 mm plate (Front Plane, +Z) with a 6 mm hole; the cut's name."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Front", (0, 0, 100, 40), 5)
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(10, 20, 3)).is_success
    assert (await adapter.exit_sketch()).is_success
    cut = await adapter.create_cut_extrude(
        ExtrusionParameters(depth=5, end_condition="ThroughAllBoth")
    )
    assert cut.is_success, cut.error
    return str(cut.data.name)


@pytest.mark.asyncio
async def test_pattern_a_row_of_holes(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    seed = await _plate_with_hole(adapter)

    unknown = await _call(
        tools["pattern_linear"],
        {
            "features": ["Nope-9"],
            "direction": "Right Plane",
            "count": 4,
            "spacing_mm": 20,
        },
        "pattern_linear unknown seed (refused)",
    )
    assert unknown["status"] == "error" and "Nope-9" in unknown["message"]
    row = await _call(
        tools["pattern_linear"],
        {"features": [seed], "direction": "Right Plane", "count": 4, "spacing_mm": 20},
        "pattern_linear 4 at 20 mm",
    )
    assert row["status"] == "success", row
    delta = row["data"]["change"]["volume_delta_mm3"]
    evidence("row vs hand", {"delta_mm3": delta, "hand_mm3": -3 * _HOLE_MM3})
    assert delta == pytest.approx(-3 * _HOLE_MM3, rel=0.005)


@pytest.mark.asyncio
async def test_pattern_a_grid_of_holes(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    seed = await _plate_with_hole(adapter)

    grid = await _call(
        tools["pattern_linear"],
        {
            "features": [seed],
            "direction": [50.0, 0.0, 0.0],
            "count": 4,
            "spacing_mm": 20,
            "direction2": "Top Plane",
            "count2": 2,
            "spacing2_mm": 15,
        },
        "pattern_linear 4 x 2 grid",
    )
    assert grid["status"] == "success", grid
    assert grid["data"]["instances"] == 8
    delta = grid["data"]["change"]["volume_delta_mm3"]
    evidence("grid vs hand", {"delta_mm3": delta, "hand_mm3": -7 * _HOLE_MM3})
    assert delta == pytest.approx(-7 * _HOLE_MM3, rel=0.005)


@pytest.mark.asyncio
async def test_pattern_along_an_axis_needs_reverse(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    seed = await _plate_with_hole(adapter)
    axis = (await adapter.create_axis("x")).data["name"]

    off = await _call(
        tools["pattern_linear"],
        {"features": [seed], "direction": axis, "count": 4, "spacing_mm": 20},
        "pattern_linear along the axis (off the plate)",
    )
    assert off["status"] == "error" and off["error_type"] == "feature_not_built"
    assert "reverse" in off["message"]
    back = await _call(
        tools["pattern_linear"],
        {
            "features": [seed],
            "direction": axis,
            "count": 4,
            "spacing_mm": 20,
            "reverse": True,
        },
        "pattern_linear along the axis, reversed",
    )
    assert back["status"] == "success", back
    assert back["data"]["change"]["volume_delta_mm3"] == pytest.approx(
        -3 * _HOLE_MM3, rel=0.005
    )


_BLOCK = (-30, -20, 30, 20)


async def _hole_block(adapter: Any) -> None:
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Top", _BLOCK, 20)


@pytest.mark.asyncio
async def test_through_hole_and_counterbore(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _hole_block(adapter)

    simple = await _call(
        tools["add_hole"],
        {"points": [[-15.0, 20.0, 0.0]], "hole_type": "simple", "diameter_mm": 10},
        "add_hole 10 mm through",
    )
    assert simple["status"] == "success", simple
    hand = math.pi * 5**2 * 20
    delta = simple["data"]["change"]["volume_delta_mm3"]
    evidence("through hole vs hand", {"delta_mm3": delta, "hand_mm3": -hand})
    assert delta == pytest.approx(-hand, rel=0.005)
    assert simple["data"]["centres_mm"][0] == pytest.approx(
        [-15.0, 20.0, 0.0], abs=1e-3
    )

    cbore = await _call(
        tools["add_hole"],
        {"points": [[15.0, 20.0, 0.0]], "hole_type": "counterbore", "size": "M6"},
        "add_hole M6 counterbore",
    )
    assert cbore["status"] == "success", cbore
    read = cbore["data"]["read_back"]
    assert read["counterbore_diameter_mm"] == pytest.approx(11.0)
    hand_cb = math.pi / 4 * (6.6**2 * (20 - 6.4) + 11.0**2 * 6.4)
    delta_cb = cbore["data"]["change"]["volume_delta_mm3"]
    evidence("counterbore vs hand", {"delta_mm3": delta_cb, "hand_mm3": -hand_cb})
    assert delta_cb == pytest.approx(-hand_cb, rel=0.005)


@pytest.mark.asyncio
async def test_tapped_holes(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _hole_block(adapter)

    m7 = await _call(
        tools["add_hole"],
        {
            "points": [[0.0, 20.0, 0.0]],
            "hole_type": "tapped",
            "size": "M7",
            "end": "blind",
            "depth_mm": 12,
        },
        "add_hole M7 (refused)",
    )
    assert m7["status"] == "error" and "ISO metric size" in m7["message"]
    spread = await _call(
        tools["add_hole"],
        {
            "points": [[0.0, 20.0, 0.0], [30.0, 10.0, 0.0]],
            "hole_type": "simple",
            "diameter_mm": 5,
        },
        "add_hole on two faces (refused)",
    )
    assert spread["status"] == "error"

    tapped = await _call(
        tools["add_hole"],
        {
            "points": [[-15.0, 20.0, 0.0], [15.0, 20.0, 0.0]],
            "hole_type": "tapped",
            "size": "M6",
            "end": "blind",
            "depth_mm": 12,
        },
        "add_hole two M6 tapped",
    )
    assert tapped["status"] == "success", tapped
    data = tapped["data"]
    assert data["count"] == 2
    centres = [c for point in data["centres_mm"] for c in point]
    assert centres == pytest.approx([-15.0, 20.0, 0.0, 15.0, 20.0, 0.0], abs=1e-3)
    assert data["read_back"]["tap_drill_diameter_mm"] == pytest.approx(5.0)
    assert data["read_back"]["thread_diameter_mm"] == pytest.approx(6.0)
    assert data["read_back"]["cosmetic_thread"] is True
    point = math.pi / 3 * 2.5**2 * 2.5 / math.tan(math.radians(59))
    each = math.pi * 3**2 * 10 + math.pi * 2.5**2 * 2 + point  # thread, drill, point
    delta = data["change"]["volume_delta_mm3"]
    evidence("tapped vs hand", {"delta_mm3": delta, "hand_mm3": -2 * each})
    assert delta == pytest.approx(-2 * each, rel=0.01)


@pytest.mark.asyncio
async def test_cosmetic_thread_on_a_shaft(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Right")).is_success
    assert (await adapter.add_circle(0, 0, 10)).is_success
    assert (await adapter.exit_sketch()).is_success
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_extrusion(ExtrusionParameters(depth=60))).is_success

    thread = await _call(
        tools["add_cosmetic_thread"],
        {"edge": [60.0, 10.0, 0.0], "size": "M20", "length_mm": 30},
        "add_cosmetic_thread M20 x 30",
    )
    assert thread["status"] == "success", thread
    data = thread["data"]
    assert data["callout"] == "M20" and data["length_mm"] == pytest.approx(30.0)
    assert data["edge_radius_mm"] == pytest.approx(10.0)
    assert data["change"]["volume_delta_mm3"] == pytest.approx(0.0, abs=1e-3)


async def _overlapping_cubes(adapter: Any) -> None:
    """Two 20 mm cubes (Front Plane, +Z), x 0..20 and 10..30, as two bodies."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Front", (0, 0, 20, 20), 20)
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(10, 0, 30, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(
        ExtrusionParameters(depth=20, merge_result=False)
    )
    assert made.is_success, made.error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("operation", "volume"),
    [("add", 12000.0), ("subtract", 4000.0), ("common", 4000.0)],
)
async def test_combine_overlapping_cubes(scratch, operation, volume):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _overlapping_cubes(adapter)
    first, second = [5.0, 10.0, 20.0], [25.0, 10.0, 20.0]
    args: dict[str, Any] = {"operation": operation}
    if operation == "subtract":
        args.update(main_body=first, bodies=[second])
    else:
        args.update(bodies=[first, second])

    combined = await _call(tools["combine_bodies"], args, f"combine_bodies {operation}")
    assert combined["status"] == "success", combined
    left = combined["data"]["bodies_after"]
    evidence(f"{operation} vs hand", {"bodies_after": left, "hand_mm3": volume})
    assert len(left) == 1
    assert left[0]["volume_mm3"] == pytest.approx(volume, rel=0.005)


@pytest.mark.asyncio
async def test_split_a_block(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Front", (-20, -10, 20, 10), 20)
    off = await adapter.create_reference_plane("Right Plane", offset=100)
    assert off.is_success, off.error

    missed = await _call(
        tools["split_body"],
        {"plane": off.data["name"]},
        "split_body with a plane off the part",
    )
    # SOLIDWORKS builds a split that changes nothing: deleted and reported.
    assert missed["status"] == "error" and missed["error_type"] == "feature_not_built"
    split = await _call(
        tools["split_body"], {"plane": "Right Plane"}, "split_body Right Plane"
    )
    assert split["status"] == "success", split
    volumes = sorted(b["volume_mm3"] for b in split["data"]["bodies_after"])
    evidence("split vs hand", {"volumes_mm3": volumes, "hand_mm3": [8000.0, 8000.0]})
    assert volumes == pytest.approx([8000.0, 8000.0], rel=0.005)


@pytest.mark.asyncio
async def test_holes_on_both_faces_of_an_l_brackets_arm(scratch):
    """Holes on an L bracket's arm land where asked, from its top or underside.

    The face used to be re-picked by ``SelectByID2`` at the first centre, which
    picks along the view: on the top face it found nothing, and on the
    underside it took the arm's end face and drilled the hole down the arm.
    """
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Front", (0, 0, 5, 150), 40)  # the wall leg
    await _block(adapter, "Front", (5, 145, 200, 150), 40)  # the shelf arm

    one_hole = math.pi * 2.5**2 * 5
    for label, y in (("top face", 150.0), ("underside", 145.0)):
        x = 165.0 if y == 150.0 else 120.0
        points = [[x, y, 12.0], [x, y, 32.0]]
        hole = await _call(
            tools["add_hole"],
            {"points": points, "hole_type": "simple", "diameter_mm": 5},
            f"add_hole 2 x 5 mm, arm {label}",
        )
        assert hole["status"] == "success", hole
        delta = hole["data"]["change"]["volume_delta_mm3"]
        evidence(f"{label} vs hand", {"delta_mm3": delta, "hand_mm3": -2 * one_hole})
        assert delta == pytest.approx(-2 * one_hole, rel=0.005)
        for got, want in zip(hole["data"]["centres_mm"], points, strict=True):
            assert got == pytest.approx(want, abs=1e-3)


@pytest.mark.asyncio
async def test_tapped_holes_in_a_side_face_away_from_the_origin(scratch):
    """Holes go into a face the origin does not project onto (COM pitfall #139).

    The face was selected from its handle, with no pick point, and the Hole
    Wizard then started at the origin's shadow on the face's plane: off this
    face, so it made nothing.
    """
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Front", (10, 20, 50, 60), 30)

    points = [[10.0, 40.0, 8.0], [10.0, 40.0, 22.0]]
    hole = await _call(
        tools["add_hole"],
        {"points": points, "hole_type": "tapped", "size": "M5", "depth_mm": 12},
        "add_hole 2 x M5 tapped, side face",
    )
    assert hole["status"] == "success", hole
    for got, want in zip(hole["data"]["centres_mm"], points, strict=True):
        assert got == pytest.approx(want, abs=1e-3)
    assert hole["data"]["change"]["volume_delta_mm3"] < -2 * math.pi * 2.1**2 * 10
