"""Mock-adapter parity for library appearances."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_apply_list_remove() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    no_doc = await adapter.apply_appearance("oak")
    no_list = await adapter.list_appearances()
    no_remove = await adapter.remove_appearance()
    await adapter.create_part()

    found = await adapter.find_appearances("brushed")
    part = await adapter.apply_appearance("brushed aluminum")
    face = await adapter.apply_appearance("oak", "face", [20, 15, 20])
    body = await adapter.apply_appearance("organic/wood/oak", "body", [20, 15, 20])
    twice = await adapter.apply_appearance("oak", "body", [1, 2, 3])
    listed = await adapter.list_appearances()

    for result in (no_doc, no_list, no_remove):
        assert "needs an active part document" in (result.error or "")
    assert [e["name"] for e in found.data["appearances"]] == [
        "brushed aluminum",
        "brushed brass",
        "brushed steel",
    ]
    assert part.data["target"] == {"kind": "part"}
    assert face.data["target"] == {"kind": "face", "face_area_mm2": 1200.0}
    assert body.data["target"] == {"kind": "body", "body": "Boss-Extrude1"}
    assert twice.is_success
    assert listed.data["count"] == 2
    assert listed.data["appearances"][1]["targets"] == [
        {"kind": "face", "face_area_mm2": 1200.0},
        {"kind": "body", "body": "Boss-Extrude1"},
    ]

    oak = await adapter.remove_appearance("oak")
    missing = await adapter.remove_appearance("oak")
    rest = await adapter.remove_appearance()

    assert oak.data["removed"] == ["oak"]
    assert missing.error == (
        "The part carries no appearance 'oak'; it carries ['brushed aluminum']."
    )
    assert rest.data == {"removed": ["brushed aluminum"], "appearances": []}


@pytest.mark.asyncio
async def test_refusals() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    bad_scope = await adapter.apply_appearance("oak", "edge")
    unknown = await adapter.apply_appearance("pine")
    blank = await adapter.remove_appearance(" ")

    assert bad_scope.error == "scope must be one of: part, body, face."
    assert unknown.error.startswith("No appearance 'pine' in the library")
    assert blank.error == "appearance is a name; leave it out to remove all."
