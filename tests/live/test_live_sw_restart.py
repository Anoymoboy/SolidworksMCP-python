"""Restart SolidWorks: refused while a part is unsaved, then reopened after."""

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.evidence import evidence
from tests.live.test_live_sw_run_gaps import _ok, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.timeout(900)
@pytest.mark.asyncio
async def test_restart_reopens_saved_part(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    path = tmp_path / "restart_check.SLDPRT"
    await _ok(tools["save_file"], {"file_path": str(path)}, "save the part")
    before = await _ok(tools["get_solidworks_health"], None, "health before")

    # A second part that was never saved blocks the restart.
    assert (await adapter.create_part(template=_part_template())).is_success
    refused = await tools["restart_solidworks"]()
    evidence("refused", refused)
    assert refused["error_type"] == "unsaved_documents", refused
    blocker = refused["data"]["unsaved"]
    assert any(d["path"] == "" for d in blocker)
    assert (await adapter.close_model(save=False)).is_success
    assert (await tools["activate_document"]({"title_or_path": str(path)}))[
        "status"
    ] == "success"

    restarted = await _ok(tools["restart_solidworks"], None, "restart")
    data = restarted["data"]
    assert data["old_pid"] == before["pid"] and data["new_pid"] != before["pid"]
    assert data["failed"] == []
    assert any(d["path"].lower() == str(path).lower() for d in data["reopened"])
    # The title drops the extension when Windows hides known extensions.
    assert data["active_document"].lower().startswith("restart_check")

    after = await _ok(tools["get_solidworks_health"], None, "health after")
    assert after["pid"] == data["new_pid"] and after["responding"]
    mass = await adapter.get_mass_properties()
    evidence("mass after restart", mass.data)
    assert mass.is_success
    assert mass.data.volume == pytest.approx(60 * 40 * 10, rel=1e-6)
