r"""Equations linked to an external file, on real SolidWorks.

A 60 x 40 mm block 10 mm deep has ``"Depth" = 10`` driving its depth
(24 000 mm³). Through MCP, as an agent calls it:

- ``link_equation_file`` on a .txt file reading ``"Depth"= 30`` and
  ``"Width"= 12`` (and a line naming a dimension the part does not have)
  takes the file's values: the depth is 30 mm (72 000 mm³) and ``Width`` is
  added; ``not_taken`` names the bad line;
- the file changed to 45 and linked again: 45 mm (108 000 mm³);
- ``list_equations`` reports the ``linked_file``; ``link: false`` unlinks
  and the equations stay;
- a file that is not there, or not a .txt file, is ``invalid_input``.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_equation_file.py::test_equations_from_a_file

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_configurations import _block, _call, _tools, _volume

DEPTH = "D1@Boss-Extrude1"


def _write(path, depth: float) -> None:
    path.write_text(
        f'"Depth"= {depth}\n"Width"= 12\n"D9@Nothing"= 5\n',
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_equations_from_a_file(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _block(adapter)
    for text in ('"Depth" = 10', f'"{DEPTH}" = "Depth"'):
        added = await _call(tools["add_equation"], {"equation": text}, f"add {text}")
        assert added["status"] == "success", added
    await _volume(adapter, "depth 10 mm", 24000.0)

    file = tmp_path / "sizes.txt"
    _write(file, 30)
    linked = await _call(
        tools["link_equation_file"], {"file_path": str(file)}, "link the file"
    )
    assert linked["status"] == "success", linked
    assert linked["data"]["linked"] is True
    assert linked["data"]["from_file"] == ["Depth", "Width", "D9@Nothing"]
    assert linked["data"]["not_taken"] == ["D9@Nothing"]
    assert linked["data"]["count"] == 3  # Depth, the driver and Width
    await _volume(adapter, "depth 30 mm from the file", 72000.0)

    _write(file, 45)
    again = await _call(
        tools["link_equation_file"], {"file_path": str(file)}, "read the file again"
    )
    assert again["status"] == "success", again
    await _volume(adapter, "depth 45 mm from the file", 108000.0)

    listed = await tools["list_equations"]()
    evidence("list_equations", listed)
    assert listed["data"]["linked_file"] == str(file.resolve())

    unlinked = await _call(tools["link_equation_file"], {"link": False}, "unlink")
    assert unlinked["status"] == "success", unlinked
    assert unlinked["data"]["linked"] is False
    assert unlinked["data"]["count"] == again["data"]["count"]

    for bad in (str(tmp_path / "none.txt"), str(tmp_path / "sizes.csv")):
        refused = await _call(
            tools["link_equation_file"], {"file_path": bad}, f"link {bad}"
        )
        assert refused["status"] == "error", refused
        assert refused["error_type"] == "invalid_input"
