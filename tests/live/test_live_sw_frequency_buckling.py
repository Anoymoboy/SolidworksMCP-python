"""Frequency and buckling studies (add-frequency-buckling-studies), on real SolidWorks.

A 20 x 20 x 400 mm Plain Carbon Steel bar along +X (sketched on the Right
Plane), fixed at x = 0, through the MCP tools as an agent would call them.

Phase A, ``test_study_types_and_setup_rules``:

- a frequency study with ``modes: 4`` reads back 4, and is still a
  frequency study with 4 modes after ``set_study_material`` (which
  re-creates an empty study);
- it runs with a fixture and no load; a load added afterwards is noted as
  pre-stressing the part;
- a buckling study reads back 1 mode by default and is refused by
  ``run_study`` without a load;
- ``modes`` on a static study is refused with ``invalid_input``.

Phase B, against hand formulas (E = 210 GPa, rho = 7800 kg/m3):

- ``test_bar_frequencies_and_pre_stress``: modes 1 and 2 (bending both
  ways) within 3 % of f1 = 1.875^2 / (2 pi) sqrt(E I / (rho A L^4)) = 104.8
  Hz; then 1000 N of compression on the free end lowers f1 to within 1 % of
  f1 sqrt(1 - P / Pcr) = 103.6 Hz;
- ``test_bar_buckling_compression_and_tension``: the critical load factor
  under 1000 N of compression within 3 % of Pcr / P = pi^2 E I / (4 L^2) / P =
  43.18; under tension no factor is positive.

Phase C, a 1500 mm 1.5 sch 40 pipe built by ``add_structural_member``,
standing on a fixed 100 x 100 x 10 mm plate at x = 0 (beams on solid blocks,
as in the static frame tests; the plate's give allows 5 %):

- ``test_beam_column_buckling``: a 60 x 60 x 10 mm block on the tip takes
  1000 N down the axis; the critical factor within 5 % of
  pi^2 E I / (4 L^2) / P = 29.7;
- ``test_beam_cantilever_frequency``: no tip block; f1 within 5 % of the
  cantilever formula on the pipe section, 20.4 Hz.

Run it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_frequency_buckling.py::test_study_types_and_setup_rules

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``); needs a licence that includes Simulation.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template

_SIDE, _LENGTH = 20.0, 400.0  # mm
_FIXED, _FREE = [0.0, 0.0, 0.0], [_LENGTH, 0.0, 0.0]  # end-face centres
_E_PA, _RHO = 210e9, 7800.0  # Plain Carbon Steel in the SOLIDWORKS library
_I_M4 = (_SIDE / 1000) ** 4 / 12
_A_M2 = (_SIDE / 1000) ** 2
_L_M = _LENGTH / 1000
#: First cantilever frequency (Hz) and fixed-free Euler load (N).
_F1_HZ = (
    1.875104**2 / (2 * math.pi) * math.sqrt(_E_PA * _I_M4 / (_RHO * _A_M2 * _L_M**4))
)
_PCR_N = math.pi**2 * _E_PA * _I_M4 / (4 * _L_M**2)
_P_N = 1000.0


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.simulation import register_simulation_tools
    from solidworks_mcp.tools.weldments import register_weldment_tools

    mcp = FastMCP("frequency-buckling-live")
    await register_simulation_tools(mcp, adapter, {})
    await register_weldment_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _bar(adapter: Any) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Right Plane")).is_success
    h = _SIDE / 2
    assert (await adapter.add_rectangle(-h, -h, h, h)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=_LENGTH))
    assert made.is_success, made.error


def _entry(listed: dict[str, Any], name: str) -> dict[str, Any]:
    return next(s for s in listed["studies"] if s["name"] == name)


@pytest.mark.asyncio
async def test_study_types_and_setup_rules(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _bar(adapter)

    created = await _ok(
        tools["create_study"],
        {"name": "Modes", "study_type": "frequency", "modes": 4},
        "frequency study, 4 modes",
    )
    assert (created["study_type"], created["modes"]) == ("frequency", 4)
    await _ok(
        tools["set_study_material"],
        {"material_name": "Plain Carbon Steel"},
        "material (re-creates the empty study)",
    )
    kept = _entry(await _ok(tools["list_studies"], None, "still frequency"), "Modes")
    assert (kept["study_type"], kept["modes"]) == ("frequency", 4)
    await _ok(tools["add_fixture"], {"faces": [_FIXED]}, "fixture at x = 0")
    await _ok(tools["run_study"], None, "frequency study runs with no load")
    load = await tools["add_load"](
        {"faces": [_FREE], "load_type": "force", "value": 1000}
    )
    evidence("a load on a frequency study", load)
    assert load["status"] == "success" and "pre-stresses" in load["message"]

    buckling = await _ok(
        tools["create_study"],
        {"name": "Buckle", "study_type": "buckling"},
        "buckling study, default modes",
    )
    assert buckling["modes"] == 1
    await _ok(tools["add_fixture"], {"faces": [_FIXED]}, "fixture at x = 0")
    refused = await tools["run_study"]()
    evidence("buckling without a load", refused)
    assert refused["status"] == "error" and "a load (add_load)" in refused["message"]

    static = await tools["create_study"]({"name": "Static", "modes": 3})
    evidence("modes on a static study", static)
    assert static["status"] == "error" and static["error_type"] == "invalid_input"
    listed = await _ok(tools["list_studies"], None, "list_studies")
    assert [s["name"] for s in listed["studies"]] == ["Modes", "Buckle"]


async def _solved(tools: dict[str, Any], label: str) -> dict[str, Any]:
    await _ok(tools["run_study"], None, f"run {label}")
    return await _ok(tools["get_study_results"], None, f"results {label}")


@pytest.mark.asyncio
async def test_bar_frequencies_and_pre_stress(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _bar(adapter)
    await _ok(
        tools["create_study"],
        {"name": "Modes", "study_type": "frequency", "modes": 4},
        "frequency study",
    )
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [_FIXED]}, "fixture at x = 0")

    free = await _solved(tools, "free of load")
    first, second = (m["frequency_hz"] for m in free["modes"][:2])
    evidence("f1, f2 vs hand", {"f1_hz": first, "f2_hz": second, "hand_hz": _F1_HZ})
    assert first == pytest.approx(_F1_HZ, rel=0.03)
    assert second == pytest.approx(_F1_HZ, rel=0.03)
    assert free["modes"][0]["period_s"] == pytest.approx(1 / first, rel=1e-4)

    await _ok(
        tools["add_load"],
        {"faces": [_FREE], "load_type": "force", "value": _P_N},
        "1000 N compression (pre-stress)",
    )
    loaded = await _solved(tools, "pre-stressed")
    hand = _F1_HZ * math.sqrt(1 - _P_N / _PCR_N)
    pre = loaded["modes"][0]["frequency_hz"]
    evidence("pre-stressed f1 vs hand", {"f1_hz": pre, "hand_hz": hand})
    assert pre == pytest.approx(hand, rel=0.01)
    assert pre < first


@pytest.mark.asyncio
async def test_bar_buckling_compression_and_tension(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _bar(adapter)
    for name, reverse in (("Compression", False), ("Tension", True)):
        await _ok(
            tools["create_study"],
            {"name": name, "study_type": "buckling", "modes": 2},
            f"buckling study ({name.lower()})",
        )
        await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
        await _ok(tools["add_fixture"], {"faces": [_FIXED]}, "fixture at x = 0")
        await _ok(
            tools["add_load"],
            {
                "faces": [_FREE],
                "load_type": "force",
                "value": _P_N,
                "reverse": reverse,
            },
            f"1000 N {name.lower()}",
        )
        results = await _solved(tools, name.lower())
        if not reverse:
            factor = results["critical_load_factor"]
            evidence(
                "critical factor vs hand", {"factor": factor, "hand": _PCR_N / _P_N}
            )
            assert factor == pytest.approx(_PCR_N / _P_N, rel=0.03)
        else:
            evidence("tension factors", results["modes"])
            assert results["critical_load_factor"] is None
            assert all(m["load_factor"] < 0 for m in results["modes"])


_PIPE = {"standard": "ansi inch", "profile_type": "pipe", "size": "1.5 sch 40"}
_OD_M, _ID_M = 48.26e-3, 40.894e-3
_PIPE_I_M4 = math.pi * (_OD_M**4 - _ID_M**4) / 64
_PIPE_A_M2 = math.pi * (_OD_M**2 - _ID_M**2) / 4
_PIPE_L_MM = 1500.0
_PIPE_L_M = _PIPE_L_MM / 1000


async def _pipe(adapter: Any, tools: dict[str, Any], tip_block: bool) -> None:
    """The pipe along +X on a plate behind x = 0; optionally a block on its tip."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    await _ok(tools["create_3d_sketch"], {})
    line = await _ok(
        tools["add_3d_line"], {"start_mm": [0, 0, 0], "end_mm": [_PIPE_L_MM, 0, 0]}
    )
    assert (await adapter.exit_sketch()).is_success
    await _ok(
        tools["add_structural_member"],
        {
            "sketch_name": "3DSketch1",
            **_PIPE,
            "groups": [{"segments": [line["segment_name"]]}],
        },
        "pipe member",
    )
    assert (await adapter.create_sketch("Right Plane")).is_success
    assert (await adapter.add_rectangle(-50, -50, 50, 50)).is_success
    assert (await adapter.exit_sketch()).is_success
    plate = await adapter.create_extrusion(
        ExtrusionParameters(depth=10, reverse_direction=True, merge_result=False)
    )
    assert plate.is_success, plate.error
    if tip_block:
        tip = await adapter.create_reference_plane("Right Plane", offset=_PIPE_L_MM)
        assert tip.is_success, tip.error
        assert (await adapter.create_sketch(tip.data["name"])).is_success
        assert (await adapter.add_rectangle(-30, -30, 30, 30)).is_success
        assert (await adapter.exit_sketch()).is_success
        block = await adapter.create_extrusion(
            ExtrusionParameters(depth=10, merge_result=False)
        )
        assert block.is_success, block.error
    assert (await adapter.set_material("Plain Carbon Steel")).is_success


async def _beam_study(tools: dict[str, Any], name: str, kind: str) -> None:
    await _ok(
        tools["create_study"], {"name": name, "study_type": kind}, f"{kind} study"
    )
    held = await _ok(tools["set_study_beams"], {}, "set_study_beams")
    assert held["beam_count"] == 1 and held["body_treatment"] == "mixed"
    await _ok(tools["add_fixture"], {"faces": [[-10, 0, 0]]}, "fixture on the plate")


@pytest.mark.asyncio
async def test_beam_column_buckling(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _pipe(adapter, tools, tip_block=True)
    await _beam_study(tools, "Column", "buckling")
    # Along Right Plane, reversed (-X, down the axis): a normal force on the
    # tip block was refused with err 16 in the probe.
    await _ok(
        tools["add_load"],
        {
            "faces": [[_PIPE_L_MM + 10, 0, 0]],
            "load_type": "force",
            "value": _P_N,
            "direction": "Right Plane",
            "reverse": True,
        },
        "1000 N down the axis",
    )
    results = await _solved(tools, "beam column")
    hand = math.pi**2 * _E_PA * _PIPE_I_M4 / (4 * _PIPE_L_M**2) / _P_N
    factor = results["critical_load_factor"]
    evidence("beam column factor vs hand", {"factor": factor, "hand": hand})
    assert factor == pytest.approx(hand, rel=0.05)


@pytest.mark.asyncio
async def test_beam_cantilever_frequency(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _pipe(adapter, tools, tip_block=False)
    await _beam_study(tools, "Pipe modes", "frequency")
    results = await _solved(tools, "beam cantilever")
    hand = (
        1.875104**2
        / (2 * math.pi)
        * math.sqrt(_E_PA * _PIPE_I_M4 / (_RHO * _PIPE_A_M2 * _PIPE_L_M**4))
    )
    first = results["modes"][0]["frequency_hz"]
    evidence("beam cantilever f1 vs hand", {"f1_hz": first, "hand_hz": hand})
    assert first == pytest.approx(hand, rel=0.05)
