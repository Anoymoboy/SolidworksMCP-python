"""Mock-adapter parity for the on-screen section cut."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_show_and_clear() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    no_doc = await adapter.clear_model_section()
    no_doc_set = await adapter.set_model_section("Top")
    await adapter.create_part()

    bad = await adapter.set_model_section("Top", "x")
    unknown = await adapter.set_model_section("Plane9")
    first = await adapter.set_model_section("right", 20)
    second = await adapter.set_model_section("Front Plane", 5, True)
    cleared = await adapter.clear_model_section()
    nothing = await adapter.clear_model_section()

    assert "needs an active" in (no_doc.error or "")
    assert "needs an active" in (no_doc_set.error or "")
    assert "offset_mm must be a number" in (bad.error or "")
    assert unknown.error == "No reference plane named 'Plane9'."
    assert first.data["section"] == {
        "plane": "Right Plane",
        "offset_mm": 20.0,
        "reverse": False,
    }
    assert second.data["replaced"]["plane"] == "Right Plane"
    assert cleared.data["removed"]["plane"] == "Front Plane"
    assert nothing.data == {"removed": None}
