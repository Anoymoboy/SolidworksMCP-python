"""Create and remove a local distance mate from the parent window."""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_insert_components import _block
from tests.live.test_live_sw_run_gaps import _ok, _tools


@pytest.mark.asyncio
async def test_wrist_mate(scratch, tmp_path):
    adapter = scratch.adapter
    parts = [await _block(scratch, tmp_path / f"block{i}.SLDPRT") for i in (1, 2)]
    wrist = str(tmp_path / "Wrist.SLDASM")
    assert (await adapter.create_assembly()).is_success
    names = []
    for i, part in enumerate(parts):
        inserted = await adapter.insert_component(part, z=80 * i, anchor="origin")
        assert inserted.is_success, inserted.error
        name = inserted.data["component"]
        names.append(name)
        assert (await adapter.set_component_state(name, fixed=i == 0)).is_success
    assert (await adapter.list_mates()).data["count"] == 0
    assert (await adapter.save_file(wrist)).is_success
    scratch.written_files.append(wrist)
    assert (await adapter.create_assembly()).is_success
    instance = (await adapter.insert_component(wrist)).data["component"]
    scope = {"subassembly": instance}
    tools = await _tools(adapter)
    top = (await adapter.get_model_info()).data["title"]
    added = await _ok(
        tools["add_mate"],
        {
            **scope,
            "component_a": names[0],
            "component_b": names[1],
            "mate_type": "distance",
            "distance": 30,
        },
        "wrist distance",
    )
    mate = added["mate"]
    assert (
        mate["subassembly"] == instance
        and mate["mated_in"].casefold() == wrist.casefold()
    )
    listed = await _ok(tools["list_mates"], scope, "wrist mates")
    assert listed["data"]["count"] == 1
    actual = listed["data"]["mates"][0]
    assert actual["name"] == mate["name"] and actual["distance_mm"] == pytest.approx(30)
    assert (await adapter.get_model_info()).data["title"] == top
    assert (await adapter.list_mates()).data["count"] == 0
    rebuilt = await adapter.rebuild_model()
    assert rebuilt.is_success and rebuilt.data["error_count"] == 0, rebuilt
    assert (await adapter.activate_document(wrist)).is_success
    z = [
        (await adapter.get_component_transform(name)).data["origin_mm"][2]
        for name in names
    ]
    assert abs(z[1] - z[0]) == pytest.approx(30, abs=0.01)
    # Exercise the referenced document without a visible child window too.
    assert (await adapter.close_model(save=False)).is_success
    assert (await adapter.activate_document(top)).is_success
    await _ok(
        tools["delete_mate"], {**scope, "name": mate["name"]}, "remove wrist distance"
    )
    assert (await adapter.list_mates(instance)).data["count"] == 0
    assert (await adapter.get_model_info()).data["title"] == top
