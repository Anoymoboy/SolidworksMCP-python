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

Run it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_assembly_simulation.py::test_a_steel_and_aluminium_bar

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
