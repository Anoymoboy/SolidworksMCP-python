"""The base adapter's weldment defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS = {
    "create_3d_sketch": (),
    "add_3d_line": ([0, 0, 0], [1, 0, 0]),
    "list_weldment_profiles": (),
    "add_structural_member": ("3DSketch1", "iso", "pipe", None, []),
    "trim_extend_members": ("end_butt1", [[0, 0, 0]], [[1, 1, 1]]),
    "add_end_cap": ([0, 0, 0], 5.0),
    "add_gusset": ([[0, 0, 0], [1, 1, 1]], 50.0, 50.0, 5.0),
    "get_structural_member": ("square tube 2 x 2 x 0.25(1)",),
    "edit_structural_member": ("square tube 2 x 2 x 0.25(1)", "3 x 3 x 0.25"),
    "create_weldment_profile": ("Sketch1", "mcp", "flat tube", "40 x 20 x 3"),
    "manage_cut_list": (),
    "insert_weldment_cut_list": ("Drawing View1",),
    "add_3d_arc": ([0, 0, 0], [1, 1, 0], [2, 0, 0]),
    "get_sketch_lengths": ("3DSketch1",),
    "trim_members_to_plane": ([[0, 0, 0]], [0, 45, 0]),
    "miter_corner": ("3DSketch1", ["Line1", "Line2"]),
    "get_body_mass_properties": (),
}


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "args"), _CALLS.items())
async def test_default_says_the_adapter_lacks_it(name, args) -> None:
    result = await getattr(SolidWorksAdapter, name)(MockSolidWorksAdapter({}), *args)

    assert not result.is_success
    assert result.error == f"{name} is not implemented by this adapter"
