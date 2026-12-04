"""The base adapter's simulation defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS = {
    "create_study": ("S",),
    "set_study_material": ("AISI 1020",),
    "add_fixture": (["mock:0"],),
    "add_load": (["mock:0"], "force", 1.0),
    "mesh_study": (),
    "run_study": (),
    "get_study_results": (),
    "set_study_beams": (),
    "add_gravity": (),
    "add_contact_set": ([], []),
    "add_bolt_connector": ({}, {}, 10.0),
    "add_pin_connector": ([], []),
    "list_studies": (),
    "add_remote_load": ([], [1.0, 0.0, 0.0], [0.0, 0.0, 0.0], "rigid"),
    "create_solid_copy": (),
    "list_study_setup": (),
    "remove_study_item": ("Force-1",),
    "add_mesh_control": (["mock:0"], None, 0.5),
    "probe_study_results": ([[1.0, 2.0, 3.0]],),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    # Call the base implementation directly: every concrete adapter overrides it.
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
