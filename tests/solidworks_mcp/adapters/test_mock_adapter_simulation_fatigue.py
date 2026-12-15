"""Mock-adapter parity for fatigue studies."""

from __future__ import annotations

import pytest

from tests.solidworks_mcp.adapters.test_mock_adapter_simulation import _block


@pytest.mark.asyncio
async def test_a_cycled_block() -> None:
    adapter = await _block()
    assert (await adapter.create_study("Static")).is_success
    assert (await adapter.create_study("Modes", "frequency")).is_success
    assert (await adapter.create_study("Fat", "fatigue")).is_success
    assert (await adapter.add_fatigue_event("Static", 10, study="Missing")).error
    short = await adapter.run_study()
    wrong = await adapter.add_fatigue_event("Static", 10, study="Static")
    modal = await adapter.add_fatigue_event("Modes", 10)
    gone = await adapter.add_fatigue_event("Nope", 10)
    bad = await adapter.add_fatigue_event("Static", 0)

    made = await adapter.add_fatigue_event("Static", 50000)
    ran = await adapter.run_study()
    read = await adapter.get_study_results()
    ratio = await adapter.add_fatigue_event(
        "Static", 1000, "ratio", 0.1, 1.0, strength_reduction_factor=0.8
    )
    zero = await adapter.add_fatigue_event("Static", 1000, "zero_based")
    await adapter.run_study()
    again = await adapter.get_study_results()

    assert "needs a fatigue event" in (short.error or "")
    assert "is not a fatigue study" in (wrong.error or "")
    assert "'Modes' is not a static study" in (modal.error or "")
    assert gone.error and "cycles must be" in (bad.error or "")
    assert made.data["events"] == 1 and made.data["strength_reduction_factor"] == 1.0
    assert ran.is_success
    assert read.data["life_cycles"]["min"] == 100000.0
    assert read.data["damage_percent"]["max"] == 50.0
    assert ratio.data["loading_ratio"] == 0.1
    assert ratio.data["strength_reduction_factor"] == 0.8
    assert zero.data["events"] == 3
    assert again.data["study_type"] == "fatigue"


@pytest.mark.asyncio
async def test_no_document() -> None:
    from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

    empty = MockSolidWorksAdapter({})
    await empty.connect()
    assert (await empty.add_fatigue_event("Static", 10)).error


@pytest.mark.asyncio
async def test_fatigue_requires_a_target_study():
    adapter = await _block()
    result = await adapter.add_fatigue_event("Static", 10, study="Missing")
    assert not result.is_success
