"""Check session tools on a new part, then on its saved copy."""

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_run_gaps import _ok, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_session_tools(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    opened = await _ok(tools["list_open_documents"], None, "active part")
    title = next(d["title"] for d in opened["documents"] if d["is_active"])
    before = await _ok(tools["list_unsaved_documents"], None, "before saving")
    part = next(d for d in before["documents"] if d["title"] == title)
    assert part["never_saved"] and part["modified"] and part["path"] == ""
    path = tmp_path / "session_check.SLDPRT"
    await _ok(tools["save_file"], {"file_path": str(path)}, "save the part")
    assert path.is_file()
    after = await _ok(tools["list_unsaved_documents"], None, "after saving")
    assert after["count"] == before["count"] - 1
    assert all(
        d["title"] != title and d["path"].lower() != str(path).lower()
        for d in after["documents"]
    )
    selected = await _ok(
        tools["select_feature"], {"feature_name": "Front Plane"}, "select a plane"
    )
    assert selected["data"]["selection_count"] > 0
    cleared = await _ok(tools["clear_selection"], None, "clear all marks")
    assert cleared["selection_count"] == 0
    health = await tools["get_solidworks_health"]()
    evidence("session health", health)
    assert health["status"] == "success", health
    assert (
        health["pid"] > 0 and health["working_set_mb"] > 0 and health["private_mb"] > 0
    )
    assert health["responding"] and health["response_ms"] > 0
    assert health["open_count"] >= 1 and health["active_document"]
