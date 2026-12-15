"""Choose which configuration an assembly component shows, on real SolidWorks.

A 60 x 40 mm block 10 mm deep gets a ``Long`` configuration 20 mm deep
(24 000 mm³ and 48 000 mm³), is saved, and goes into an assembly. Through the
MCP tools, as an agent calls them:

- ``insert_component`` with ``configuration: long`` shows ``Long``: the
  component weighs in at 48 000 mm³;
- ``set_component_configuration`` switches it to ``Default`` (24 000 mm³)
  and back;
- an unknown configuration is ``not_found`` on insert and on switching, and
  the component keeps the one it showed.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_component_configuration.py::test_choose_a_component_configuration

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_configurations import DEPTH, _block
from tests.live.test_live_sw_run_gaps import _ok, _tools


async def _volume(tools: dict, name: str, hand: float) -> None:
    mass = await _ok(
        tools["get_component_mass_properties"], {"components": [name]}, f"{name} mass"
    )
    volume = mass["data"]["components"][0]["volume_mm3"]
    evidence(f"{name} volume", {"volume_mm3": volume, "hand_mm3": hand})
    assert volume == pytest.approx(hand, rel=0.001)


@pytest.mark.asyncio
async def test_choose_a_component_configuration(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = str(tmp_path / "config_block.SLDPRT")
    await _block(adapter)
    assert (await adapter.add_configuration("Long")).is_success
    assert (
        await adapter.set_dimension_in_configurations(DEPTH, 20, ["Long"])
    ).is_success
    assert (await adapter.activate_configuration("Default")).is_success
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)

    await _ok(tools["create_assembly"], {"name": "ConfigAssembly"}, "create_assembly")
    unknown = await tools["insert_component"](
        {"file_path": path, "configuration": "Short"}
    )
    evidence("insert an unknown configuration", unknown)
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"

    inserted = await _ok(
        tools["insert_component"],
        {"file_path": path, "configuration": "long"},
        "insert showing Long",
    )
    name = inserted["component"]["component"]
    assert inserted["component"]["configuration"] == "Long"
    await _volume(tools, name, 48000.0)

    switched = await _ok(
        tools["set_component_configuration"],
        {"component": name, "configuration": "Default"},
        "switch to Default",
    )
    assert switched["data"]["previous"] == "Long"
    assert switched["data"]["configuration"] == "Default"
    assert switched["data"]["configurations"] == ["Default", "Long"]
    await _volume(tools, name, 24000.0)

    wrong = await tools["set_component_configuration"](
        {"component": name, "configuration": "Short"}
    )
    evidence("switch to an unknown configuration", wrong)
    assert wrong["status"] == "error" and wrong["error_type"] == "not_found"

    back = await _ok(
        tools["set_component_configuration"],
        {"component": name, "configuration": "Long"},
        "switch back to Long",
    )
    assert back["data"]["previous"] == "Default"
    await _volume(tools, name, 48000.0)
