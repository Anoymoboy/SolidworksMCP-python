"""Create and measure the sample DB9 harness on SOLIDWORKS 2025."""

from pathlib import Path

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _tools

_CONNECTOR = Path(
    r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\design library\routing\electrical\db9 male.sldprt"
)


@pytest.mark.asyncio
async def test_db9_harness(scratch, tmp_path):
    if not _CONNECTOR.is_file():
        pytest.skip(f"Routing design library connector missing: {_CONNECTOR}")
    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = str(tmp_path / "routing.SLDASM")
    before = scratch._baseline
    try:
        assert (await adapter.create_assembly()).is_success
        saved = await adapter.save_file(path)
        assert saved.is_success, saved.error
        scratch.written_files.append(path)
        made = await tools["create_route"](
            {
                "connector_path": str(_CONNECTOR),
                "points_mm": [[100, 0, 0], [100, 50, 0]],
            }
        )
        evidence("DB9 route", made)
        if made.get("error_type") == "routing_unavailable":
            pytest.skip(made["hint"])
        assert made["status"] == "success", made
        data = made["data"]
        assert data["segment_count"] == 1
        assert 150 <= data["length_mm"] <= 160
        read = await tools["list_routes"]()
        evidence("DB9 segments and wires", read)
        assert read["status"] == "success", read
        (route,) = read["data"]["routes"]
        assert route["component"] == data["component"]
        assert route["length_mm"] == pytest.approx(data["length_mm"])
        (segment,) = route["segments"]
        assert segment["sketch_segment_count"] == 5
        assert segment["route_type"] == 0
        assert route["wires"] == []
    finally:
        _close_new(scratch, tmp_path, before)


@pytest.mark.asyncio
async def test_db9_between_connectors(scratch, tmp_path):
    if not _CONNECTOR.is_file():
        pytest.skip(f"Routing design library connector missing: {_CONNECTOR}")
    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = str(tmp_path / "routing_pair.SLDASM")
    before = scratch._baseline
    try:
        assert (await adapter.create_assembly()).is_success
        saved = await adapter.save_file(path)
        assert saved.is_success, saved.error
        scratch.written_files.append(path)
        inserted = await adapter.insert_component(
            str(_CONNECTOR), 200, 50, 0, anchor="origin"
        )
        assert inserted.is_success, inserted.error
        name = inserted.data["component"]
        evidence("DB9 end connector", inserted.data)
        made = await tools["create_route"](
            {
                "end_component": name,
                "connector_path": str(_CONNECTOR),
                "points_mm": [[100, 0, 0], [100, 50, 0]],
            }
        )
        evidence("DB9 pair route", made)
        if made.get("error_type") == "routing_unavailable":
            pytest.skip(made["hint"])
        assert made["status"] == "success", made
        data = made["data"]
        assert data["segment_count"] == 1
        assert data["end_component"] == name
        assert data["end_stub_mm"] == pytest.approx([200, 50, -33.71], abs=0.01)
        assert 255 <= data["length_mm"] <= 268
        read = await tools["list_routes"]()
        evidence("DB9 pair segments and wires", read)
        assert read["status"] == "success", read
        (route,) = read["data"]["routes"]
        assert route["component"] == data["component"]
        assert route["length_mm"] == pytest.approx(data["length_mm"])
        (segment,) = route["segments"]
        assert segment["sketch_segment_count"] == 9
        assert segment["route_type"] == 0
        assert route["wires"] == []
    finally:
        _close_new(scratch, tmp_path, before)


def _close_new(scratch, tmp_path, before):
    adapter = scratch.adapter

    # Close the parent first, then any harness or library windows opened here.
    def close_new():
        from solidworks_mcp.adapters.solidworks.com_utils import flag

        owned = []
        for doc in scratch._open_docs():
            flag(adapter, doc, "GetTitle", "GetPathName")
            title = doc.GetTitle()
            if not title or title in before:
                continue
            saved_path = doc.GetPathName()
            if (
                not saved_path
                or Path(saved_path).is_relative_to(tmp_path)
                or Path(saved_path) == _CONNECTOR
            ):
                owned.append(title)
        for title in sorted(owned, key=lambda t: not t.lower().startswith("routing")):
            adapter.swApp.CloseDoc(title)

    closed = adapter._handle_com_operation("close_routing_documents", close_new)
    assert closed.is_success, closed.error
