"""Mock-adapter parity for component configurations."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_insert_and_switch() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()

    plain = await adapter.insert_component("C:/parts/block.SLDPRT")
    long = await adapter.insert_component("C:/parts/block.SLDPRT", configuration="long")
    unknown = await adapter.insert_component("C:/parts/block.SLDPRT", configuration="X")
    switched = await adapter.set_component_configuration("component-1", "Long")
    back = await adapter.set_component_configuration("component-2", "default")
    blank = await adapter.set_component_configuration(" ", "Long")
    none = await adapter.set_component_configuration("component-1", " ")
    missing = await adapter.set_component_configuration("component-1", None)  # type: ignore[arg-type]
    ghost = await adapter.set_component_configuration("ghost", "Long")
    bad = await adapter.set_component_configuration("component-1", "Short")
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()
    on_part = await part.set_component_configuration("component-1", "Long")

    assert plain.data["configuration"] == "Default"
    assert long.data["configuration"] == "Long"
    assert "block.SLDPRT has no configuration named 'X'" in (unknown.error or "")
    assert switched.data == {
        "component": "component-1",
        "configuration": "Long",
        "previous": "Default",
        "configurations": ["Default", "Long"],
    }
    assert back.data["previous"] == "Long" and back.data["configuration"] == "Default"
    assert blank.error == "component is required."
    assert "configuration must name one" in (none.error or "")
    assert missing.error == "configuration is required."
    assert "No component named 'ghost'" in (ghost.error or "")
    assert "has no configuration named 'Short'" in (bad.error or "")
    assert "assembly" in (on_part.error or "").lower()
