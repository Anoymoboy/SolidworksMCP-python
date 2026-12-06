r"""Fatigue studies (add-fatigue-study), on real SolidWorks.

A 20 x 10 x 100 mm 7075-T6 (SN) bar on rollers at z = 0, x = 0 and y = 0
(no Poisson restraint), 50 kN axial on z = 100: the static study's stress is
a uniform 250 MPa. The material's library S-N curve (cycles, MPa): 7000 318,
1e4 315, 1.7e4 310, 1e5 250, 1e6 190, 1e7 140, 4e7 135, read log-log.

- Fully reversed, 50 000 cycles: life 1e5 (the curve at 250 MPa), damage
  50 %, load factor S(5e4) / 250 = 271.9 / 250 = 1.088.
- The same with Kf 0.8: the curve at 250 / 0.8 = 312.5 MPa, 1.30e4 cycles.
- Zero based, 50 000 cycles: an amplitude of 125 MPa is below the curve's
  last point, so the life is its 4e7 cycles; load factor 271.9 / 125.
- A fatigue study with no event is refused before it solves.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_fatigue_study.py::test_a_cycled_bar

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template, _tools

_CURVE = [
    (7000, 318),
    (1e4, 315),
    (1.7e4, 310),
    (1e5, 250),
    (1e6, 190),
    (1e7, 140),
    (4e7, 135),
]


def _life(stress: float) -> float:
    """Cycles at ``stress`` MPa on the curve, log-log."""
    for (n1, s1), (n2, s2) in zip(_CURVE, _CURVE[1:], strict=False):
        if s2 <= stress <= s1:
            t = math.log(stress / s1) / math.log(s2 / s1)
            return math.exp(math.log(n1) + t * math.log(n2 / n1))
    return _CURVE[-1][0]


def _strength(cycles: float) -> float:
    """MPa at ``cycles`` on the curve, log-log."""
    for (n1, s1), (n2, s2) in zip(_CURVE, _CURVE[1:], strict=False):
        if n1 <= cycles <= n2:
            t = math.log(cycles / n1) / math.log(n2 / n1)
            return math.exp(math.log(s1) + t * math.log(s2 / s1))
    raise ValueError(cycles)


@pytest.mark.asyncio
async def test_a_cycled_bar(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 20, 10)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=100))).is_success
    assert (await adapter.set_material("7075-T6 (SN)")).is_success

    await _ok(tools["create_study"], {"name": "Static"}, "static")
    for point in ([10, 5, 0], [0, 5, 50], [10, 0, 50]):
        await _ok(
            tools["add_fixture"],
            {"faces": [point], "fixture_type": "roller"},
            f"roller {point}",
        )
    await _ok(
        tools["add_load"],
        {"faces": [[10, 5, 100]], "load_type": "force", "value": 50000},
        "50 kN",
    )
    await _ok(tools["run_study"], {}, "run static")
    static = await _ok(tools["get_study_results"], {}, "static results")

    async def fatigue(name, label, **event):  # noqa: ANN001, ANN003, ANN202
        await _ok(tools["create_study"], {"name": name, "study_type": "fatigue"}, name)
        await _ok(
            tools["add_fatigue_event"],
            {"static_study": "Static", "cycles": 50000, **event},
            f"event {label}",
        )
        await _ok(tools["run_study"], {}, f"run {label}")
        return await _ok(tools["get_study_results"], {}, f"results {label}")

    reversed_ = await fatigue("Reversed", "fully reversed")
    reduced = await fatigue("Reduced", "Kf 0.8", strength_reduction_factor=0.8)
    zero = await fatigue("Zero", "zero based", loading="zero_based")
    await _ok(
        tools["create_study"], {"name": "Empty", "study_type": "fatigue"}, "empty"
    )
    refused = await tools["run_study"]({})
    evidence("fatigue study with no event (refused)", refused)

    hand = {
        "life": _life(250),
        "load_factor": _strength(5e4) / 250,
        "life_kf": _life(250 / 0.8),
        "load_factor_zero": _strength(5e4) / 125,
    }
    evidence("hand", {k: round(v, 4) for k, v in hand.items()})
    assert static["von_mises_mpa"]["max"]["value"] == pytest.approx(250, rel=0.01)
    life = reversed_["life_cycles"]
    assert (life["min"] + life["max"]) / 2 == pytest.approx(hand["life"], rel=0.05)
    damage = reversed_["damage_percent"]
    assert (damage["min"] + damage["max"]) / 2 == pytest.approx(50, rel=0.05)
    assert reversed_["load_factor"]["min"] == pytest.approx(
        hand["load_factor"], rel=0.01
    )
    assert reduced["life_cycles"]["min"] == pytest.approx(hand["life_kf"], rel=0.05)
    assert zero["life_cycles"]["min"] == pytest.approx(4e7)
    assert zero["load_factor"]["min"] == pytest.approx(
        hand["load_factor_zero"], rel=0.01
    )
    assert refused["status"] == "error" and refused["error_type"] == "invalid_input"
