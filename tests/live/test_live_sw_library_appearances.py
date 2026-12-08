r"""Library appearances on a part, body and face (add-library-appearances), live.

A 40 x 30 x 20 mm block (x 0..40, y 0..30, z 0..20; top face 1200 mm2).
Through MCP as an agent would call them:

- find_appearances "brass" lists brushed brass among the library's files;
- apply_appearance brushed aluminum on the part, brushed brass on the top
  face (picked at (20, 15, 20)) and on the body: the read-back shows the part,
  the 1200 mm2 face and the body "Boss-Extrude1" (brass is one material with
  two targets);
- remove_appearance brushed brass takes both targets and leaves aluminum;
  remove_appearance with nothing named takes the rest;
- an unknown name is not_found, a point for the part is invalid_input.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_library_appearances.py::test_appearances_on_a_block

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_remove_material import _tools
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


@pytest.mark.asyncio
async def test_appearances_on_a_block(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success

    found = await _call(tools["find_appearances"], {"search": "brass"}, "find")
    part = await _call(
        tools["apply_appearance"], {"appearance": "brushed aluminum"}, "part"
    )
    face = await _call(
        tools["apply_appearance"],
        {"appearance": "brushed brass", "scope": "face", "point_mm": [20, 15, 20]},
        "face",
    )
    body = await _call(
        tools["apply_appearance"],
        {
            "appearance": "metal/brass/brushed brass",
            "scope": "body",
            "point_mm": [20, 15, 20],
        },
        "body",
    )
    listed = await _call(tools["list_appearances"], {}, "list")
    brass = await _call(
        tools["remove_appearance"], {"appearance": "brushed brass"}, "remove brass"
    )
    rest = await _call(tools["remove_appearance"], {}, "remove rest")
    unknown = await _call(
        tools["apply_appearance"], {"appearance": "no such finish"}, "unknown"
    )
    wrong = await _call(
        tools["apply_appearance"],
        {"appearance": "brushed aluminum", "point_mm": [0, 0, 0]},
        "point for part",
    )

    assert found["status"] == "success", found
    assert "brushed brass" in [a["name"] for a in found["data"]["appearances"]]
    assert part["status"] == "success", part
    assert part["data"]["target"] == {"kind": "part"}
    assert face["status"] == "success", face
    assert face["data"]["target"]["face_area_mm2"] == pytest.approx(1200.0, abs=1e-3)
    assert body["status"] == "success", body
    assert body["data"]["target"]["kind"] == "body"
    by_name = {a["name"]: a for a in listed["data"]["appearances"]}
    assert set(by_name) == {"brushed aluminum", "brushed brass"}
    kinds = sorted(t["kind"] for t in by_name["brushed brass"]["targets"])
    assert kinds == ["body", "face"]
    assert brass["data"]["removed"] == ["brushed brass"]
    assert [a["name"] for a in brass["data"]["appearances"]] == ["brushed aluminum"]
    assert rest["data"]["removed"] == ["brushed aluminum"]
    assert rest["data"]["appearances"] == []
    assert unknown["error_type"] == "not_found"
    assert wrong["error_type"] == "invalid_input"
