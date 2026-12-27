"""Simulation studies on assemblies (add-assembly-simulation), on real SolidWorks.

Phase A, ``test_a_steel_and_aluminium_bar``: two 10 x 10 x 50 mm bars, saved
as parts (both Plain Carbon Steel), inserted end to end along X into a new
assembly. Through the MCP tools as an agent would call them:

- ``list_faces`` with ``component`` lists one bar's faces in its own part
  coordinates;
- a static study on the assembly; the second bar set to 6061 Alloy with
  ``set_study_material`` and ``component``;
- fixed at x = 0 (the first bar's end), 1000 N axial on x = 100 (the second
  bar's end), both faces named by component and point;
- the maximum displacement within 2 % of F (L / (E1 A) + L / (E2 A)), with
  each E as ``set_study_material`` reads it back; the summed reaction 1000 N;
- a part-style point refused with ``invalid_input``, an unknown component
  with ``not_found``, and ``set_study_beams`` refused on an assembly.

Phase B, ``test_b_contact_sets``: two 10 x 10 x 100 mm steel bars side by
side in Y, each a cantilever fixed at x = 0, with 1000 N pressing the upper
bar onto the lower one. Three static studies:

- ``Bonded`` (no contact set): the bars act as one 20 mm deep beam;
- ``NoPen``, a ``no_penetration`` set on the touching faces: the bars bend
  together and share the load, tip deflection F L^3 / (8 E (2 I)), 3 %;
- ``Free``, a ``free`` set: the upper bar alone carries it, F L^3 / (8 E I);
- ``list_studies`` counts the contact sets; a set within one component and a
  no-penetration set on a frequency study are refused with ``invalid_input``.

Phase C, connectors, on two 100 x 50 x 10 mm steel plates with a 10 mm hole
each, lapped 50 mm so the holes line up; plate A is fixed at its far end:

- ``test_c_bolted_lap_joint``: a bolt refused while the plates have no
  contact set; then a no-penetration set and a 10 mm bolt; 1000 N pulls
  plate B's top face away from A. B pivots on the overlap's edge, so the
  bolt's axial force is within 1 % of the lever value 1000 N x 50 / 25 =
  2000 N, and the summed reaction is 1000 N;
- ``test_c_keyed_pin``: a free contact set and a keyed pin; 1000 N pulls B
  along its length. The pin's shear is within 1 % of 1000 N and its bending
  within 1 % of 1000 N x 10 mm = 10 N·m (the plates' mid-planes are 10 mm
  apart);
- ``test_c_bonded_bars_frequency``: two 20 x 20 x 200 mm steel bars bonded
  end to end and fixed at x = 0; the first frequency within 3 % of the
  one-piece 400 mm cantilever's 104.8 Hz.

Run each with ``tests\\scripts\\live_demo.ps1``, e.g.::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_assembly_simulation.py::test_c_bolted_lap_joint

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``); needs a licence that includes Simulation.
"""

from __future__ import annotations

import glob
import os
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template

_SIDE, _LENGTH, _FORCE = 10.0, 50.0, 1000.0


def _assembly_template() -> str | None:
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Assembly.ASMDOT")
    )
    return found[-1] if found else None


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools
    from solidworks_mcp.tools.simulation import register_simulation_tools

    mcp = FastMCP("assembly-simulation-live")
    await register_modeling_tools(mcp, adapter, {})
    await register_simulation_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _bar(adapter: Any, path: str, length: float = _LENGTH) -> None:
    """A 10 x 10 mm Plain Carbon Steel bar along +X, saved at ``path``."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Right Plane")).is_success
    h = _SIDE / 2
    assert (await adapter.add_rectangle(-h, -h, h, h)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=length))
    assert made.is_success, made.error
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    saved = await adapter.save_file(path)
    assert saved.is_success, saved.error


async def _save_assembly(scratch: Any, tmp_path: Any) -> None:
    """Save the new assembly, as ``run_study`` asks before a solve.

    It does not prevent the solver's own faults (COM pitfalls #138 and #144);
    it keeps the work when SOLIDWORKS closes on one.
    """
    path = str(tmp_path / "assembly.SLDASM")
    scratch.written_files.append(path)
    saved = await scratch.adapter.save_file(path)
    assert saved.is_success, saved.error


@pytest.mark.asyncio
async def test_a_steel_and_aluminium_bar(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    paths = [str(tmp_path / "steel_bar.SLDPRT"), str(tmp_path / "alu_bar.SLDPRT")]
    scratch.written_files.extend(paths)
    for path in paths:
        await _bar(adapter, path)
    made = await adapter.create_assembly(template=_assembly_template())
    assert made.is_success, made.error
    names = []
    for path, x in zip(paths, (0.0, _LENGTH), strict=True):
        inserted = await adapter.insert_component(path, x, 0.0, 0.0)
        assert inserted.is_success, inserted.error
        names.append(inserted.data["component"])
    await _save_assembly(scratch, tmp_path)
    steel, alu = names

    listed = await _ok(tools["list_faces"], {"component": alu}, f"list_faces {alu}")
    assert listed["face_count"] == 6
    assert all(f["component"] == alu for f in listed["faces"])

    await _ok(tools["create_study"], {"name": "Bar"}, "static study on the assembly")
    steel_props = await _ok(
        tools["set_study_material"],
        {"material_name": "Plain Carbon Steel", "component": steel},
        f"{steel}: Plain Carbon Steel",
    )
    alu_props = await _ok(
        tools["set_study_material"],
        {"material_name": "6061 Alloy", "component": alu},
        f"{alu}: 6061 Alloy",
    )
    fixed = {"component": steel, "point_mm": [0.0, 0.0, 0.0]}
    end = {"component": alu, "point_mm": [_LENGTH, 0.0, 0.0]}
    await _ok(tools["add_fixture"], {"faces": [fixed]}, "fixture on the steel end")
    await _ok(
        tools["add_load"],
        {"faces": [end], "load_type": "force", "value": _FORCE},
        "1000 N on the aluminium end",
    )
    await _ok(tools["run_study"], None, "run_study")
    results = await _ok(tools["get_study_results"], None, "get_study_results")

    area = _SIDE * _SIDE
    hand = (
        _FORCE
        * _LENGTH
        / area
        * (
            1 / steel_props["elastic_modulus_mpa"]
            + 1 / alu_props["elastic_modulus_mpa"]
        )
    )
    top = results["displacement_mm"]["max_resultant"]["value"]
    evidence(
        "series bar vs hand",
        {"max_mm": top, "hand_mm": hand, "reaction_n": results["reaction_force_n"]},
    )
    assert top == pytest.approx(hand, rel=0.02)
    assert abs(results["reaction_force_n"]["x"]) == pytest.approx(_FORCE, rel=5e-3)

    for faces, error_type in (
        ([[0.0, 0.0, 0.0]], "invalid_input"),
        ([{"component": "Nope-1", "point_mm": [0.0, 0.0, 0.0]}], "not_found"),
    ):
        refused = await tools["add_fixture"]({"faces": faces})
        evidence(f"refused ({error_type})", refused)
        assert refused["status"] == "error" and refused["error_type"] == error_type
    beams = await tools["set_study_beams"]({})
    evidence("set_study_beams on an assembly", beams)
    assert beams["status"] == "error"
    assert "requires an active part document" in beams["message"]
    assert os.path.isfile(paths[0])


_CANTILEVER = 100.0


async def _solve_tip(tools: dict[str, Any], name: str, setup: Any) -> float:
    """Tip deflection (mm) of the pressed bar in a new study ``name``."""
    await _ok(tools["create_study"], {"name": name}, f"study {name}")
    await setup()
    await _ok(tools["run_study"], None, f"run {name}")
    results = await _ok(tools["get_study_results"], None, f"results {name}")
    assert abs(results["reaction_force_n"]["y"]) == pytest.approx(_FORCE, rel=5e-3)
    return results["displacement_mm"]["max_resultant"]["value"]


@pytest.mark.asyncio
async def test_b_contact_sets(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    paths = [str(tmp_path / "lower_bar.SLDPRT"), str(tmp_path / "upper_bar.SLDPRT")]
    scratch.written_files.extend(paths)
    for path in paths:
        await _bar(adapter, path, _CANTILEVER)
    made = await adapter.create_assembly(template=_assembly_template())
    assert made.is_success, made.error
    names = []
    for path, y in zip(paths, (0.0, _SIDE), strict=True):
        inserted = await adapter.insert_component(path, 0.0, y, 0.0)
        assert inserted.is_success, inserted.error
        names.append(inserted.data["component"])
    await _save_assembly(scratch, tmp_path)
    lower, upper = names
    h, mid = _SIDE / 2, _CANTILEVER / 2
    lower_top = [{"component": lower, "point_mm": [mid, h, 0.0]}]
    upper_bottom = [{"component": upper, "point_mm": [mid, -h, 0.0]}]
    props: dict[str, Any] = {}

    async def common(contact: str | None) -> None:
        props.update(
            await _ok(
                tools["set_study_material"],
                {"material_name": "Plain Carbon Steel"},
                "both bars: Plain Carbon Steel",
            )
        )
        ends = [{"component": n, "point_mm": [0.0, 0.0, 0.0]} for n in names]
        await _ok(tools["add_fixture"], {"faces": ends}, "both bars fixed at x = 0")
        await _ok(
            tools["add_load"],
            {
                "faces": [{"component": upper, "point_mm": [mid, h, 0.0]}],
                "load_type": "force",
                "value": _FORCE,
            },
            "1000 N down on the upper bar",
        )
        if contact:
            await _ok(
                tools["add_contact_set"],
                {
                    "faces_a": lower_top,
                    "faces_b": upper_bottom,
                    "contact_type": contact,
                },
                f"{contact} contact set",
            )

    bonded = await _solve_tip(tools, "Bonded", lambda: common(None))
    loose = await _solve_tip(tools, "NoPen", lambda: common("no_penetration"))
    free = await _solve_tip(tools, "Free", lambda: common("free"))

    inertia = _SIDE**4 / 12
    one_bar = _FORCE * _CANTILEVER**3 / (8 * props["elastic_modulus_mpa"] * inertia)
    evidence(
        "tip deflection vs hand",
        {
            "bonded_mm": bonded,
            "no_penetration_mm": loose,
            "no_penetration_hand_mm": one_bar / 2,
            "free_mm": free,
            "free_hand_mm": one_bar,
        },
    )
    assert loose == pytest.approx(one_bar / 2, rel=0.03)
    assert free == pytest.approx(one_bar, rel=0.03)
    assert bonded < loose / 2

    listed = await _ok(tools["list_studies"], None, "list_studies")
    counts = {s["name"]: s["contact_set_count"] for s in listed["studies"]}
    assert counts == {"Bonded": 0, "NoPen": 1, "Free": 1}

    same = await tools["add_contact_set"](
        {"faces_a": lower_top, "faces_b": [{"component": lower, "point_mm": [0, 0, 0]}]}
    )
    evidence("a set within one component", same)
    assert same["status"] == "error" and same["error_type"] == "invalid_input"
    await _ok(tools["create_study"], {"name": "Freq", "study_type": "frequency"})
    freq = await tools["add_contact_set"](
        {"faces_a": lower_top, "faces_b": upper_bottom}
    )
    evidence("no penetration on a frequency study", freq)
    assert freq["status"] == "error" and freq["error_type"] == "invalid_input"


#: Plate A's hole is at part (25, 25), B's at (75, 25); both r 5 mm, 10 mm thick.
_PLATE, _HOLE_R = (100.0, 50.0, 10.0), 5.0


async def _plate(adapter: Any, path: str, hole_x: float) -> None:
    """A 100 x 50 x 10 mm steel plate with a 10 mm hole at (hole_x, 25)."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    length, width, thick = _PLATE
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front Plane")).is_success
    assert (await adapter.add_rectangle(0.0, 0.0, length, width)).is_success
    assert (await adapter.add_circle(hole_x, width / 2, _HOLE_R)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=thick))
    assert made.is_success, made.error
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    saved = await adapter.save_file(path)
    assert saved.is_success, saved.error


async def _lap_joint(scratch: Any, tmp_path: Any) -> tuple[dict[str, Any], str, str]:
    """Plates A and B lapped 50 mm, holes in line; returns (tools, A, B)."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    paths = [str(tmp_path / "plate_a.SLDPRT"), str(tmp_path / "plate_b.SLDPRT")]
    scratch.written_files.extend(paths)
    await _plate(adapter, paths[0], 25.0)
    await _plate(adapter, paths[1], 75.0)
    made = await adapter.create_assembly(template=_assembly_template())
    assert made.is_success, made.error
    names = []
    # insert_component centres the part on the point: A where its part
    # coordinates are the assembly's, B 50 mm back and on top, holes in line.
    for path, centre in zip(paths, ((50.0, 25.0, 5.0), (0.0, 25.0, 15.0)), strict=True):
        inserted = await adapter.insert_component(path, *centre)
        assert inserted.is_success, inserted.error
        names.append(inserted.data["component"])
    await _save_assembly(scratch, tmp_path)
    return tools, names[0], names[1]


async def _contact(tools: dict[str, Any], a: str, b: str, kind: str) -> None:
    await _ok(
        tools["add_contact_set"],
        {
            "faces_a": [{"component": a, "point_mm": [90.0, 25.0, 10.0]}],
            "faces_b": [{"component": b, "point_mm": [10.0, 25.0, 0.0]}],
            "contact_type": kind,
        },
        f"{kind} contact between the plates",
    )


async def _hold_a(tools: dict[str, Any], a: str) -> None:
    await _ok(
        tools["add_fixture"],
        {"faces": [{"component": a, "point_mm": [100.0, 25.0, 5.0]}]},
        "plate A fixed at its far end",
    )


@pytest.mark.asyncio
async def test_c_bolted_lap_joint(scratch, tmp_path):
    tools, a, b = await _lap_joint(scratch, tmp_path)
    await _ok(tools["create_study"], {"name": "Bolted"}, "static study")
    bolt = {
        "head_edge": {"component": b, "point_mm": [80.0, 25.0, 10.0]},
        "nut_edge": {"component": a, "point_mm": [30.0, 25.0, 0.0]},
        "shank_diameter_mm": 10.0,
    }
    loose = await tools["add_bolt_connector"](bolt)
    evidence("a bolt with no contact set", loose)
    assert loose["status"] == "error" and loose["error_type"] == "invalid_input"

    await _contact(tools, a, b, "no_penetration")
    added = await _ok(tools["add_bolt_connector"], bolt, "a 10 mm bolt")
    assert added["shank_diameter_mm"] == pytest.approx(10.0)
    await _hold_a(tools, a)
    await _ok(
        tools["add_load"],
        {
            "faces": [{"component": b, "point_mm": [20.0, 25.0, 10.0]}],
            "load_type": "force",
            "value": _FORCE,
            "reverse": True,
        },
        "1000 N pulling plate B's top away",
    )
    await _ok(tools["run_study"], None, "run_study")
    results = await _ok(tools["get_study_results"], None, "get_study_results")

    (force,) = results["connector_forces"]
    lever = _FORCE * 50.0 / 25.0
    evidence(
        "bolt axial force vs lever",
        {
            "axial_n": force["axial_n"],
            "hand_n": lever,
            "reaction_n": results["reaction_force_n"],
        },
    )
    assert force["type"] == "bolt"
    assert abs(force["axial_n"]) == pytest.approx(lever, rel=0.01)
    assert abs(results["reaction_force_n"]["z"]) == pytest.approx(_FORCE, rel=5e-3)


@pytest.mark.asyncio
async def test_c_bolt_preload_is_an_axial_force(scratch, tmp_path):
    """1000 N of preload solves to about 1000 N in the bolt, not a torque."""
    tools, a, b = await _lap_joint(scratch, tmp_path)
    await _ok(tools["create_study"], {"name": "Preload"}, "static study")
    await _contact(tools, a, b, "no_penetration")
    added = await _ok(
        tools["add_bolt_connector"],
        {
            "head_edge": {"component": b, "point_mm": [80.0, 25.0, 10.0]},
            "nut_edge": {"component": a, "point_mm": [30.0, 25.0, 0.0]},
            "shank_diameter_mm": 10.0,
            "preload_n": 1000.0,
        },
        "a 10 mm bolt with 1000 N preload",
    )
    assert added["preload_type"] == "axial"
    await _hold_a(tools, a)
    await _ok(
        tools["add_load"],
        {
            "faces": [{"component": b, "point_mm": [20.0, 25.0, 10.0]}],
            "load_type": "force",
            "value": 1.0,
            "reverse": True,
        },
        "1 N on plate B, far below the preload",
    )
    await _ok(tools["run_study"], None, "run_study")
    results = await _ok(tools["get_study_results"], None, "get_study_results")

    (force,) = results["connector_forces"]
    evidence("bolt axial force vs 1000 N preload", {"axial_n": force["axial_n"]})
    # As a torque, 1000 N·m on a 10 mm bolt would be about 500 kN.
    assert abs(force["axial_n"]) == pytest.approx(1000.0, rel=0.02)


@pytest.mark.asyncio
async def test_c_keyed_pin(scratch, tmp_path):
    tools, a, b = await _lap_joint(scratch, tmp_path)
    await _ok(tools["create_study"], {"name": "Pinned"}, "static study")
    await _contact(tools, a, b, "free")
    await _ok(
        tools["add_pin_connector"],
        {
            "faces_a": [{"component": a, "point_mm": [30.0, 25.0, 5.0]}],
            "faces_b": [{"component": b, "point_mm": [80.0, 25.0, 5.0]}],
            "keyed": True,
        },
        "a keyed pin through both holes",
    )
    await _hold_a(tools, a)
    await _ok(
        tools["add_load"],
        {
            "faces": [{"component": b, "point_mm": [0.0, 25.0, 5.0]}],
            "load_type": "force",
            "value": _FORCE,
            "reverse": True,
        },
        "1000 N pulling plate B along its length",
    )
    await _ok(tools["run_study"], None, "run_study")
    results = await _ok(tools["get_study_results"], None, "get_study_results")

    (force,) = results["connector_forces"]
    moment = _FORCE * _PLATE[2] / 1000.0
    evidence(
        "pin forces vs hand",
        {
            "shear_n": force["shear_n"],
            "bending_n_m": force["bending_n_m"],
            "hand": {"shear_n": _FORCE, "bending_n_m": moment},
        },
    )
    assert force["type"] == "pin"
    assert abs(force["shear_n"]) == pytest.approx(_FORCE, rel=0.01)
    assert abs(force["bending_n_m"]) == pytest.approx(moment, rel=0.01)


@pytest.mark.asyncio
async def test_c_bonded_bars_frequency(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters
    from tests.live.test_live_sw_frequency_buckling import _F1_HZ

    adapter = scratch.adapter
    tools = await _tools(adapter)
    paths = [str(tmp_path / "long_1.SLDPRT"), str(tmp_path / "long_2.SLDPRT")]
    scratch.written_files.extend(paths)
    for path in paths:
        assert (await adapter.create_part(template=_part_template())).is_success
        assert (await adapter.create_sketch("Right Plane")).is_success
        assert (await adapter.add_rectangle(-10.0, -10.0, 10.0, 10.0)).is_success
        assert (await adapter.exit_sketch()).is_success
        made = await adapter.create_extrusion(ExtrusionParameters(depth=200.0))
        assert made.is_success, made.error
        assert (await adapter.set_material("Plain Carbon Steel")).is_success
        assert (await adapter.save_file(path)).is_success
    made = await adapter.create_assembly(template=_assembly_template())
    assert made.is_success, made.error
    names = []
    for path, x in zip(paths, (0.0, 200.0), strict=True):
        inserted = await adapter.insert_component(path, x, 0.0, 0.0)
        assert inserted.is_success, inserted.error
        names.append(inserted.data["component"])
    await _save_assembly(scratch, tmp_path)

    await _ok(
        tools["create_study"],
        {"name": "Modes", "study_type": "frequency", "modes": 2},
        "frequency study on the bonded bars",
    )
    await _ok(
        tools["add_fixture"],
        {"faces": [{"component": names[0], "point_mm": [0.0, 0.0, 0.0]}]},
        "fixed at x = 0",
    )
    await _ok(tools["run_study"], None, "run_study")
    results = await _ok(tools["get_study_results"], None, "get_study_results")

    first = results["modes"][0]["frequency_hz"]
    evidence("bonded bars f1 vs one-piece bar", {"f1_hz": first, "hand_hz": _F1_HZ})
    assert first == pytest.approx(_F1_HZ, rel=0.03)
