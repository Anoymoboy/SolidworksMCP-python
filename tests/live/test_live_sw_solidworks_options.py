"""Read, change and restore SolidWorks options.

Image quality (``shaded_deviation``) is a document setting, so a scratch
part is open; the other options are the application's.
"""

import pytest

from tests.live.test_live_sw_file_conversion import _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_solidworks_options(scratch):
    live_adapter = scratch.adapter
    tools = await _tools(live_adapter)
    assert (await live_adapter.create_part(template=_part_template())).is_success

    async def read():
        result = await tools["get_solidworks_options"]()
        assert result["status"] == "success", result
        assert len(result["options"]) == 9
        return result["options"]

    initial = await read()
    deviation = initial["shaded_deviation"]
    assert 0 < deviation <= 1, "Cannot safely restore the reported deviation"
    original = {k: initial[k] for k in ("shaded_deviation", "verification_on_rebuild")}
    target = {
        "verification_on_rebuild": not original["verification_on_rebuild"],
        "shaded_deviation": deviation * 0.9,
    }
    try:
        changed = await tools["set_solidworks_options"](input_data=target)
        assert changed["status"] == "success", changed
        current = await read()
        assert current["verification_on_rebuild"] is target["verification_on_rebuild"]
        # SOLIDWORKS snaps image quality to slider steps.
        assert current["shaded_deviation"] == pytest.approx(
            target["shaded_deviation"], rel=0.02
        )
    finally:
        for key, value in original.items():
            await tools["set_solidworks_options"](input_data={key: value})
        restored = await read()
        assert (
            restored["verification_on_rebuild"] is original["verification_on_rebuild"]
        )
        assert restored["shaded_deviation"] == pytest.approx(deviation, rel=1e-6)
