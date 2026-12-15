"""Compare registered add-ins to COM and cycle only an idle utility."""

import pytest

from tests.live.test_live_sw_file_conversion import _tools


async def _entries(tools):
    result = await tools["list_addins"]()
    assert result["status"] == "success", result
    return result["addins"]


@pytest.mark.asyncio
async def test_loaded_flags(live_adapter):
    entries = await _entries(await _tools(live_adapter))
    assert any(
        "simulation" in entry["name"].lower() or entry["loaded"] for entry in entries
    )
    observed = live_adapter._handle_com_operation(
        "check_addins",
        lambda: {
            entry["clsid"]: live_adapter.swApp.GetAddInObject(entry["clsid"])
            is not None
            for entry in entries
        },
    )
    assert observed.is_success, observed
    assert observed.data == {entry["clsid"]: entry["loaded"] for entry in entries}


@pytest.mark.asyncio
async def test_cycle_idle_utility(live_adapter):
    tools = await _tools(live_adapter)
    if (await tools["list_open_documents"]())["documents"]:
        pytest.skip("Close documents before cycling a utility")
    entries = await _entries(tools)
    entry = next(
        (
            row
            for name in ("solidworks utilities", "solidworks toolbox")
            for row in entries
            if row["name"].lower() == name
        ),
        None,
    )
    if entry is None:
        pytest.skip("Utilities and Toolbox are absent")

    async def switch(state):
        result = await tools["set_addin"](
            input_data={"clsid": entry["clsid"], "loaded": state}
        )
        current = next(
            row for row in await _entries(tools) if row["clsid"] == entry["clsid"]
        )
        assert current["loaded"] is state, result
        assert current["load_at_startup"] == entry["load_at_startup"]
        assert result["status"] == "success", result

    try:
        if not entry["loaded"]:
            await switch(True)
        await switch(False)
        await switch(True)
    finally:
        await switch(entry["loaded"])
