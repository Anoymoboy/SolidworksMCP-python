"""Mock harness data belongs to the saved assembly."""

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_mock_routes(tmp_path):
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    path = tmp_path / "db9.sldprt"
    points = [[100, 0, 0], [100, 50, 0]]
    assert not (await adapter.list_routes()).is_success
    assert not (await adapter.create_route(str(path), points)).is_success
    await adapter.create_assembly()
    assert (
        "save the assembly first"
        in (await adapter.create_route(str(path), points)).error
    )
    await adapter.save_file(str(tmp_path / "main.sldasm"))
    assert "must end" in (await adapter.create_route("bad.txt", points)).error
    assert "does not exist" in (await adapter.create_route(str(path), points)).error
    path.touch()
    assert "points_mm" in (await adapter.create_route(str(path), [])).error
    made = await adapter.create_route(str(path), points)
    assert made.data["length_mm"] == pytest.approx(155.71, abs=0.01)
    assert made.data["points_mm"][-1] == [100, 50, -33.71]
    await adapter.create_route(str(path), [[0, 0, -60]], "A", False)
    first, second = (await adapter.list_routes()).data["routes"]
    assert first["component"] == made.data["component"] != second["component"]
    assert first["segments"][0]["sketch_segment_count"] == 5
    assert second["length_mm"] == pytest.approx(36.29)
    await adapter.create_assembly()
    assert (await adapter.list_routes()).data == {"routes": []}


@pytest.mark.asyncio
async def test_mock_two_connectors(tmp_path):
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    await adapter.save_file(str(tmp_path / "main.sldasm"))
    path = tmp_path / "db9.sldprt"
    path.touch()
    inserted = await adapter.insert_component(str(path), 200, 50, 0, anchor="origin")
    name = inserted.data["component"]
    made = await adapter.create_route(
        str(path), [[100, 0, 0], [100, 50, 0]], end_component=name
    )
    assert made.data["end_component"] == name
    assert made.data["end_stub_mm"] == [200, 50, -33.71]
    assert made.data["length_mm"] == pytest.approx(261.42, abs=0.01)
    (route,) = (await adapter.list_routes()).data["routes"]
    (segment,) = route["segments"]
    assert segment["sketch_segment_count"] == 9
