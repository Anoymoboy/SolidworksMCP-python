"""Live: check_interference says where each overlap is and which are internal.

An agent checking a robot arm got hundreds of pairs, most inside one
imported multibody board, with no way to tell them apart or to drop the
zero-volume ones. Built here:

- two 40x30x20 blocks at the same place (they overlap completely, 24000 mm^3);
- one part of two bodies (merge off) that overlap each other, 10x10x20 mm.

``check_interference`` through the server's circuit breaker must report:

- the multibody part's own pair as ``within_one_component`` with a box of
  10x10x20 mm;
- the block pair with its ~24000 mm^3 overlap and a box;
- with ``min_volume_mm3`` above every overlap, nothing listed and all of
  them counted in ``below_min_volume``.
"""

from __future__ import annotations

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter):  # noqa: ANN001, ANN202
    from fastmcp import FastMCP

    from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter
    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("interference-live")
    await register_tools(mcp, CircuitBreakerAdapter(adapter), {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _rect_extrude(adapter, x0, y0, x1, y1, merge=True):  # noqa: ANN001, ANN202
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(x0, y0, x1, y1)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(
        ExtrusionParameters(depth=20, merge_result=merge)
    )
    assert made.is_success, made.error


@pytest.mark.asyncio
async def test_interference_details(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "id_block.SLDPRT")
    multi = str(tmp_path / "id_multi.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    await _rect_extrude(adapter, 0, 0, 40, 30)
    assert (await adapter.save_file(block)).is_success
    assert (await adapter.create_part(template=_part_template())).is_success
    await _rect_extrude(adapter, 100, 0, 140, 30)
    await _rect_extrude(adapter, 130, 10, 160, 20, merge=False)
    assert (await adapter.save_file(multi)).is_success
    assert (await adapter.create_assembly()).is_success
    for path, x in ((block, 0.0), (block, 0.0), (multi, 0.0)):
        assert (await adapter.insert_component(path, x, 0.0, 0.0)).is_success

    found = await tools["check_interference"]({})
    evidence("check_interference", found)
    assert found["status"] == "success", found
    data = found["data"]
    pairs = data["interferences"]
    inside = [p for p in pairs if p["within_one_component"]]
    assert len(inside) == 1 and inside[0]["components"][0].startswith("id_multi")
    size = [inside[0]["box_mm"][i + 3] - inside[0]["box_mm"][i] for i in range(3)]
    assert sorted(round(s, 1) for s in size) == [10.0, 10.0, 20.0]
    blocks = [
        p for p in pairs if all(c.startswith("id_block") for c in p["components"])
    ]
    assert len(blocks) == 1 and blocks[0]["volume_mm3"] == pytest.approx(
        24000, rel=0.01
    )
    assert all(p["box_mm"] and p["center_mm"] for p in pairs)
    assert data["between_components"] + data["within_one_component"] == len(pairs)

    big = max(p["volume_mm3"] for p in pairs) + 1
    filtered = await tools["check_interference"]({"min_volume_mm3": big})
    evidence("everything below the limit", filtered)
    assert filtered["data"]["interferences"] == []
    assert filtered["data"]["below_min_volume"] == len(pairs)
    assert filtered["data"]["interference_found"] is False
