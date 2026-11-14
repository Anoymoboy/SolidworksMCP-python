"""The base adapter's sheet metal defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS = {
    "create_base_flange": ("Sketch1", 2.0, 2.0),
    "get_sheet_metal_parameters": (),
    "set_sheet_metal_flat": (True,),
    "set_sheet_metal_bend_parameters": ("k_factor",),
    "add_edge_flange": ([[0, 0, 0]], 10.0),
    "add_miter_flange": ([[0, 0, 0]], [[0, 0, 0], [0, 15, 0]]),
    "add_hem": ([[0, 0, 0]],),
    "add_closed_corner": ([[0, 0, 0]],),
    "add_sketched_bend": ([0, 0, 0], [[0, -20, 0], [0, 20, 0]], [-25, 0, 0]),
    "add_unfold": ([50, 2, 30],),
    "add_fold": ([50, 2, 30],),
    "insert_forming_tool": ("louver", [10, 0, 5]),
    "pattern_forming_tool": ("louver1", [1, 0, 0], 30.0, 3),
    "edit_flange_profile": ("Edge-Flange1", 10.0),
    "set_bend_radius": ("Edge-Flange1", 5.0),
    "apply_gauge_table": ("alu.xlsx", "Gauge 14"),
    "check_flat_pattern": (),
    "convert_to_sheet_metal": ([0, 40, 0], 1.5, 1.5, [[0, 40, 30]]),
    "add_jog": ([0, 0, 0], [[0, -20, 0], [0, 20, 0]], [-25, 0, 0], 10.0),
}


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "args"), _CALLS.items())
async def test_default_says_the_adapter_lacks_it(name, args) -> None:
    # Call the base implementation directly: every concrete adapter overrides it.
    result = await getattr(SolidWorksAdapter, name)(MockSolidWorksAdapter({}), *args)

    assert not result.is_success
    assert result.error == f"{name} is not implemented by this adapter"
