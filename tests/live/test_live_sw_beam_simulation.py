"""Beam studies on real SolidWorks (add-beam-simulation, phases A and B).

``test_a_frame_reads_back_as_beams_with_a_solid_plate`` builds a three-member
pipe frame (1000 mm along X, 800 mm up Y from its end, 600 mm along Z from
the origin) with the weldment tools, plus a 100 x 100 x 10 mm plate under the
origin as its own body, then through the simulation tools:

- ``set_study_beams`` with no arguments reads three beams and one solid
  plate, converts nothing and recalculates the joints;
- the Y member, named by a point on it, becomes a truss with section values
  that read back;
- the plate, named by its body name, becomes a beam and goes back to solid;
- an unknown body is refused with ``invalid_input``, changing nothing.

The phase B tests solve a 1500 mm pipe cantilever standing on a fixed
100 x 100 x 10 mm plate at x = 0, with a 60 x 60 x 10 mm block on its tip
(each its own body), against beam theory. 1500 mm, not 1000: the plate's give
adds a fixed amount to the tip deflection, +4.5 % at 1000 mm and +2.9 % at
1500 mm in the probe (design.md), against a 5 % limit.

- ``test_a_tip_load_through_a_block_bends_the_cantilever``: 1000 N down on
  the block, and a fixture on a beam's face is refused;
- ``test_a_per_length_load_along_the_beam``: 2000 N/m down along the beam;
- ``test_gravity_alone_reacts_the_weight``: ``add_gravity`` (then edited)
  gives a reaction of m x 9.81;
- ``test_an_axial_load_gives_p_over_a`` (phase C): the beam's axial stress
  under 1000 N along it is P / A on the profile's area. The tip-load test
  also checks the worst-case beam stress against M c / I and the listing.

Run it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_beam_simulation.py

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``); needs a licence that includes Simulation.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template

_PIPE = {"standard": "ansi inch", "profile_type": "pipe", "size": "1.5 sch 40"}
_OD_RADIUS_MM = 24.13
_ID_RADIUS_MM = 20.447
#: Second moment of area of 1.5 sch 40 pipe, mm4 (pi/64 (D^4 - d^4)).
_I_MM4 = math.pi * ((2 * _OD_RADIUS_MM) ** 4 - (2 * _ID_RADIUS_MM) ** 4) / 64
_E_MPA = 210000.0  # Plain Carbon Steel
_L_MM = 1500.0


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.simulation import register_simulation_tools
    from solidworks_mcp.tools.weldments import register_weldment_tools

    mcp = FastMCP("beam-simulation-live")
    await register_weldment_tools(mcp, adapter, {})
    await register_simulation_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


def _elements(data: dict[str, Any]) -> dict[str, str]:
    return {row["name"]: row["element"] for row in data["bodies"]}


@pytest.mark.asyncio
async def test_a_frame_reads_back_as_beams_with_a_solid_plate(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _ok(tools["create_3d_sketch"], {})
    segments = []
    for start, end in (
        ([0, 0, 0], [1000, 0, 0]),
        ([1000, 0, 0], [1000, 800, 0]),
        ([0, 0, 0], [0, 0, 600]),
    ):
        line = await _ok(tools["add_3d_line"], {"start_mm": start, "end_mm": end})
        segments.append(line["segment_name"])
    assert (await adapter.exit_sketch()).is_success
    await _ok(
        tools["add_structural_member"],
        {
            "sketch_name": "3DSketch1",
            **_PIPE,
            "groups": [{"segments": [s]} for s in segments],
        },
    )
    assert (await adapter.create_sketch("Top Plane")).is_success
    assert (await adapter.add_rectangle(-50, -50, 50, 50)).is_success
    assert (await adapter.exit_sketch()).is_success
    plate = await adapter.create_extrusion(
        ExtrusionParameters(depth=10, reverse_direction=True, merge_result=False)
    )
    assert plate.is_success, plate.error
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    await _ok(tools["create_study"], {"name": "Frame"})

    held = await _ok(tools["set_study_beams"], {}, "set_study_beams (all)")
    elements = _elements(held)
    assert sorted(elements.values()) == ["beam", "beam", "beam", "solid"]
    plate_name = next(n for n, e in elements.items() if e == "solid")
    assert held["changed"] == []
    assert held["body_treatment"] == "mixed" and held["beam_count"] == 3
    assert held["joints_recalculated"] is True
    beam = next(row for row in held["bodies"] if row["element"] == "beam")
    # SOLIDWORKS' J for the pipe: 2I of the section (pi/32 (D^4 - d^4)).
    assert beam["torsional_constant_mm4"] == pytest.approx(257975.6, rel=1e-3)
    assert beam["shear_factor_y"] > 0 and beam["shear_factor_z"] > 0

    truss = await _ok(
        tools["set_study_beams"],
        {
            "bodies": [[1000 + _OD_RADIUS_MM, 400, 0]],
            "element": "truss",
            "torsional_constant_mm4": 27800,
            "shear_factor_y": 1,
            "shear_factor_z": 1,
        },
        "set_study_beams (Y member a truss)",
    )
    changed = truss["changed"]
    assert len(changed) == 1
    row = next(r for r in truss["bodies"] if r["name"] == changed[0])
    assert row["element"] == "truss"
    assert row["torsional_constant_mm4"] == pytest.approx(27800, rel=1e-6)
    assert (row["shear_factor_y"], row["shear_factor_z"]) == (1.0, 1.0)
    assert sorted(_elements(truss).values()) == ["beam", "beam", "solid", "truss"]

    as_beam = await _ok(
        tools["set_study_beams"], {"bodies": [plate_name]}, "plate as a beam"
    )
    assert _elements(as_beam)[plate_name] == "beam"
    assert as_beam["body_treatment"] == "beam"
    back = await _ok(
        tools["set_study_beams"],
        {"bodies": [plate_name], "element": "solid"},
        "plate back to solid",
    )
    assert _elements(back)[plate_name] == "solid"
    assert back["changed"] == [plate_name]

    refused = await tools["set_study_beams"]({"bodies": ["no such body"]})
    evidence("set_study_beams (unknown body)", refused)
    assert refused["status"] == "error"
    assert refused["error_type"] == "invalid_input"
    after = await _ok(
        tools["set_study_beams"], {"bodies": [changed[0]], "element": "truss"}
    )
    assert after["changed"] == []  # the refusal changed nothing


async def _cantilever(adapter: Any, tools: dict[str, Any]) -> None:
    """The pipe cantilever, its plate at x = 0, its tip block and a study."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    await _ok(tools["create_3d_sketch"], {})
    line = await _ok(
        tools["add_3d_line"], {"start_mm": [0, 0, 0], "end_mm": [_L_MM, 0, 0]}
    )
    assert (await adapter.exit_sketch()).is_success
    await _ok(
        tools["add_structural_member"],
        {
            "sketch_name": "3DSketch1",
            **_PIPE,
            "groups": [{"segments": [line["segment_name"]]}],
        },
    )
    assert (await adapter.create_sketch("Right Plane")).is_success
    assert (await adapter.add_rectangle(-50, -50, 50, 50)).is_success
    assert (await adapter.exit_sketch()).is_success
    plate = await adapter.create_extrusion(
        ExtrusionParameters(depth=10, reverse_direction=True, merge_result=False)
    )
    assert plate.is_success, plate.error
    tip = await adapter.create_reference_plane("Right Plane", offset=_L_MM)
    assert tip.is_success, tip.error
    assert (await adapter.create_sketch(tip.data["name"])).is_success
    assert (await adapter.add_rectangle(-30, -30, 30, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    block = await adapter.create_extrusion(
        ExtrusionParameters(depth=10, merge_result=False)
    )
    assert block.is_success, block.error
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    await _ok(tools["create_study"], {"name": "Cantilever"})
    held = await _ok(tools["set_study_beams"], {}, "set_study_beams")
    assert held["beam_count"] == 1 and held["body_treatment"] == "mixed"
    await _ok(tools["add_fixture"], {"faces": [[-10, 0, 0]]}, "fixture on the plate")


async def _solve(tools: dict[str, Any]) -> dict[str, Any]:
    await _ok(tools["run_study"], {}, "run_study")
    return await _ok(tools["get_study_results"], {}, "get_study_results")


def _down(results: dict[str, Any]) -> tuple[float, float]:
    """(summed vertical reaction N, largest downward displacement mm)."""
    reaction = results["reaction_force_n"]["y"]
    sag = -results["displacement_mm"]["uy"]["min"]["value"]
    return reaction, sag


@pytest.mark.asyncio
async def test_a_tip_load_through_a_block_bends_the_cantilever(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _cantilever(adapter, tools)

    refused = await tools["add_fixture"]({"faces": [[_L_MM / 2, _OD_RADIUS_MM, 0]]})
    evidence("add_fixture on the beam's face (refused)", refused)
    assert refused["status"] == "error"
    assert refused["error_type"] == "invalid_input"
    assert "treats as a beam" in refused["message"]

    await _ok(
        tools["add_load"],
        {
            "faces": [[_L_MM + 10, 0, 0]],
            "load_type": "force",
            "value": 1000,
            "direction": "Top Plane",
            "reverse": True,
        },
        "1000 N on the tip block",
    )
    results = await _solve(tools)
    reaction, sag = _down(results)
    hand = 1000 * _L_MM**3 / (3 * _E_MPA * _I_MM4)
    evidence(
        "tip load vs P L^3 / 3EI",
        {"reaction_n": reaction, "sag_mm": sag, "hand_mm": hand},
    )
    assert reaction == pytest.approx(1000, rel=5e-3)
    assert sag == pytest.approx(hand, rel=0.05)
    # Phase C: beam stresses, and von Mises scoped to the plate and block.
    assert results["body_treatment"] == "mixed" and results["beam_count"] == 1
    assert results["von_mises_scope"] == "solid bodies"
    worst = results["beam_stress_mpa"]["worst_case"]
    peak = max(abs(worst["min"]["value"]), abs(worst["max"]["value"]))
    mc_i = 1000 * _L_MM * _OD_RADIUS_MM / _I_MM4
    evidence("worst-case beam stress vs M c / I", {"peak_mpa": peak, "hand_mpa": mc_i})
    assert peak == pytest.approx(mc_i, rel=0.03)
    listed = await _ok(tools["list_studies"], None, "list_studies")
    entry = listed["studies"][0]
    assert (entry["body_treatment"], entry["beam_count"]) == ("mixed", 1)


@pytest.mark.asyncio
async def test_a_per_length_load_along_the_beam(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _cantilever(adapter, tools)

    load = await _ok(
        tools["add_load"],
        {
            "beams": "all",
            "load_type": "force",
            "value": 2000,
            "per_length": True,
            "direction": "Top Plane",
            "reverse": True,
        },
        "2000 N/m along the beam",
    )
    total = 2000 * _L_MM / 1000
    assert load["beams"][0]["length_mm"] == pytest.approx(_L_MM, rel=1e-3)
    assert load["applied_total_n"] == pytest.approx(total, rel=1e-3)
    reaction, sag = _down(await _solve(tools))
    hand = 2.0 * _L_MM**4 / (8 * _E_MPA * _I_MM4)  # w in N/mm
    evidence(
        "uniform load vs w L^4 / 8EI",
        {"reaction_n": reaction, "sag_mm": sag, "hand_mm": hand},
    )
    assert reaction == pytest.approx(total, rel=5e-3)
    assert sag == pytest.approx(hand, rel=0.05)


@pytest.mark.asyncio
async def test_gravity_alone_reacts_the_weight(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _cantilever(adapter, tools)
    mass = await adapter.get_mass_properties()
    assert mass.is_success, mass.error
    weight = mass.data.mass * 9.81

    first = await _ok(tools["add_gravity"], {"acceleration_m_s2": 5}, "add_gravity (5)")
    assert first["replaced"] is False
    again = await _ok(tools["add_gravity"], {}, "add_gravity (edited to 9.81)")
    assert again["replaced"] is True
    assert again["vector_m_s2"] == pytest.approx([0, 0, -9.81])
    studies = await _ok(tools["list_studies"], None, "list_studies")
    assert studies["studies"][0]["load_count"] == 1  # edited, not added twice
    reaction, _sag = _down(await _solve(tools))
    evidence(
        "gravity vs m g",
        {"reaction_n": reaction, "mass_kg": mass.data.mass, "m_g_n": weight},
    )
    assert reaction == pytest.approx(weight, rel=5e-3)


@pytest.mark.asyncio
async def test_an_axial_load_gives_p_over_a(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _cantilever(adapter, tools)
    await _ok(
        tools["add_load"],
        {
            "faces": [[_L_MM + 10, 0, 0]],
            "load_type": "force",
            "value": 1000,
            "direction": "Right Plane",
        },
        "1000 N along the member",
    )
    results = await _solve(tools)
    area = math.pi * (_OD_RADIUS_MM**2 - _ID_RADIUS_MM**2)
    axial = results["beam_stress_mpa"]["axial"]
    peak = max(abs(axial["min"]["value"]), abs(axial["max"]["value"]))
    evidence("axial beam stress vs P / A", {"peak_mpa": peak, "hand_mpa": 1000 / area})
    assert peak == pytest.approx(1000 / area, rel=0.01)


#: The frame benchmark part (cable, main beam, cross beam as imported bodies);
#: the test works on a copy. Unset: the test is skipped.
_FRAME_PART_ENV = "SOLIDWORKS_MCP_BEAM_FRAME_PART"
#: Its own study's answer and a 2D hand estimate (design.md, open question 4).
_FILE_STUDY_MM, _HAND_2D_MM = 75.35, 35.8


async def _block(
    adapter: Any, plane: str, offset: float, rect: tuple, reverse: bool
) -> None:
    """A 10 mm block on ``plane`` (offset mm), its own body."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    name = plane
    if offset:
        made = await adapter.create_reference_plane(plane, offset=offset)
        assert made.is_success, made.error
        name = made.data["name"]
    assert (await adapter.create_sketch(name)).is_success
    assert (await adapter.add_rectangle(*rect)).is_success
    assert (await adapter.exit_sketch()).is_success
    block = await adapter.create_extrusion(
        ExtrusionParameters(depth=10, reverse_direction=reverse, merge_result=False)
    )
    assert block.is_success, block.error


@pytest.mark.asyncio
async def test_the_frame_benchmark_part_through_the_tools(scratch, tmp_path):
    """Task 5.2: the frame benchmark approximation; recorded, not a pass mark.

    Joints A (0, 2000, 0) and B (0, 0, 0) are fixed and C (4000, 0, 300) takes
    250 N; here each is a small solid block the member end touches. The cable
    is a slender beam (a truss end does not bond to block A), 3400 N goes on
    the cross beam and 500 N/m on the main beam, and gravity acts on
    everything.
    """
    import os
    import shutil

    source = os.environ.get(_FRAME_PART_ENV)
    if not source or not os.path.isfile(source):
        pytest.skip(f"set {_FRAME_PART_ENV} to the frame benchmark part")
    copy = str(tmp_path / "frame_copy.SLDPRT")
    shutil.copyfile(source, copy)
    scratch.written_files.append(copy)
    adapter = scratch.adapter
    tools = await _tools(adapter)
    opened = await adapter.open_model(copy)
    assert opened.is_success, opened.error

    await _block(adapter, "Top Plane", 2000, (-15, -15, 15, 15), False)  # A
    await _block(adapter, "Right Plane", 0, (-70, -70, 70, 70), True)  # B
    await _block(adapter, "Front Plane", 300, (3960, -70, 4040, 70), False)  # C
    await _ok(tools["create_study"], {"name": "Frame tools"})
    held = await _ok(
        tools["set_study_beams"],
        {"bodies": ["Imported2", "Imported3"], "torsional_constant_mm4": 27800},
        "members as beams",
    )
    assert held["beam_count"] == 2
    # The cable is a slender beam, not a truss: its top end only touches
    # block A, and a truss end does not bond to a solid face (the study is
    # then a mechanism and the solver never finishes). A 12 mm rod's bending
    # stiffness is negligible, so it still behaves as a cable.
    await _ok(
        tools["set_study_beams"],
        {"bodies": ["Imported1"], "torsional_constant_mm4": math.pi * 6**4 / 2},
        "cable as a slender beam",
    )
    for point in ([0, 2010, 0], [-10, 0, 0]):
        await _ok(tools["add_fixture"], {"faces": [point]}, f"fixture at {point}")
    down = {"load_type": "force", "direction": "Top Plane", "reverse": True}
    await _ok(
        tools["add_load"],
        {"faces": [[4000, 0, 310]], "value": 250, **down},
        "250 N at C",
    )
    await _ok(
        tools["add_load"],
        {"beams": ["Imported3"], "value": 3400, **down},
        "3400 N on the cross beam",
    )
    spread = await _ok(
        tools["add_load"],
        {"beams": ["Imported2"], "value": 500, "per_length": True, **down},
        "500 N/m on the main beam",
    )
    await _ok(tools["add_gravity"], {}, "gravity")
    listed = await _ok(tools["list_studies"], None, "list_studies")
    entry = next(s for s in listed["studies"] if s["name"] == "Frame tools")
    assert (entry["body_treatment"], entry["beam_count"]) == ("mixed", 3)

    results = await _solve(tools)
    mass = await adapter.get_mass_properties()
    assert mass.is_success, mass.error
    applied = 250 + 3400 + spread["applied_total_n"] + mass.data.mass * 9.81
    top = results["displacement_mm"]["max_resultant"]["value"]
    evidence(
        "frame benchmark approximation",
        {
            "max_displacement_mm": top,
            "file_study_mm": _FILE_STUDY_MM,
            "hand_2d_mm": _HAND_2D_MM,
            "reaction_y_n": results["reaction_force_n"]["y"],
            "applied_n": applied,
            "worst_case_mpa": results["beam_stress_mpa"]["worst_case"],
        },
    )
    assert results["reaction_force_n"]["y"] == pytest.approx(applied, rel=5e-3)
