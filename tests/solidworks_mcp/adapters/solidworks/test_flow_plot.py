"""Colour maps of flow results (``flow_plot``): requests, drawing, the PNG, the method."""

from __future__ import annotations

import struct
import zlib
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import flow_plot as fp
from tests.solidworks_mcp.adapters.solidworks.test_flow_simulation import (
    PATH,
    _Doc,
    _Model,
    doc,  # noqa: F401 - the fixture
)
from tests.solidworks_mcp.adapters.solidworks.test_flow_simulation import (
    _Adapter as _FlowAdapter,
)

PNG = "C:\\out\v.png"


class _Adapter(fp.SolidWorksFlowPlotMixin, _FlowAdapter):
    """The flow fakes' adapter with the plot method."""


def test_plot_request() -> None:
    made = fp.plot_request("YX", 0, [-6, 6, -2, 202], 102, PNG)
    assert made == {
        "plane": "xy",
        "offset_mm": 0.0,
        "bounds_mm": [-6.0, 6.0, -2.0, 202.0],
        "width": 6,
        "height": 102,
        "output_path": PNG,
    }
    assert fp.plot_request("z-x", 1, [0, 1, 0, 1], None, PNG)["width"] == 200
    assert fp.plot_request("zy", 1, [0, 100, 0, 1], 50, PNG)["height"] == 2
    for args, message in (
        (("ab", 0, [0, 1, 0, 1], None, PNG), "plane must be one of"),
        (("xy", True, [0, 1, 0, 1], None, PNG), "offset_mm must be"),
        (("xy", 0, [0, 1, 0], None, PNG), "bounds_mm must be"),
        (("xy", 0, [1, 0, 0, 1], None, PNG), "bounds_mm must be"),
        (("xy", 0, [0, 1, 0, float("nan")], None, PNG), "bounds_mm must be"),
        (("xy", 0, [0, 1, 0, 1], 4, PNG), "pixels must be"),
        (("xy", 0, [0, 1, 0, 1], 5.5, PNG), "pixels must be"),
        (("xy", 0, [0, 1, 0, 1], None, "C:\\out\v.jpg"), "a .png file path"),
        (("xy", 0, [0, 1, 0, 1], None, "v.png"), "an absolute path"),
    ):
        with pytest.raises(ValueError, match=message):
            fp.plot_request(*args)


def test_colours_and_rendering() -> None:
    assert fp.colour(0) == (0, 0, 255) and fp.colour(1) == (255, 0, 0)
    assert fp.colour(-1) == (0, 0, 255) and fp.colour(2) == (255, 0, 0)
    assert fp.colour(0.5) == (0, 200, 0)
    rows, drawn = fp.render([[None, 1.0], [2.0, 3.0]])
    assert drawn == {"min": 1.0, "max": 3.0, "in_fluid_fraction": 0.75}
    assert rows[0][0] == (200, 200, 200) and rows[0][1] == (0, 0, 255)
    assert len(rows[0]) == 2 + 6 + 16 and rows[0][-1] == (255, 0, 0)
    flat, _ = fp.render([[5.0, 5.0]])
    assert flat[0][0] == (0, 0, 255)
    with pytest.raises(ValueError, match="does not cut the fluid"):
        fp.render([[None, None]])


def test_png_bytes_decode() -> None:
    rows = [[(255, 0, 0), (0, 0, 255)], [(0, 255, 0), (1, 2, 3)]]
    data = fp.png_bytes(rows)

    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    length = struct.unpack(">I", data[33:37])[0]
    raw = zlib.decompress(data[41 : 41 + length])
    assert (width, height) == (2, 2)
    assert raw == b"\x00\xff\x00\x00\x00\x00\xff\x00\x00\xff\x00\x01\x02\x03"


@pytest.mark.asyncio
async def test_export_flow_plot(
    doc: _Doc,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    from solidworks_mcp.adapters.solidworks import flow_field

    sent: list[Any] = []

    def child(part: str, year: str, request: dict) -> dict:
        sent.append((part, year, request))
        grid = request["grid"]
        return {
            "result_file": "1.fld",
            "grid": [
                [None] + [0.01 * i for i in range(1, grid["width"])]
                for _ in range(grid["height"])
            ],
        }

    monkeypatch.setattr(flow_field, "run_child", child)
    adapter = _Adapter()
    await adapter.create_flow_project("Pipe")
    out = str(tmp_path / "v.png")
    made = await adapter.export_flow_plot(
        "Velocity", "xy", 0, [-6, 6, 0, 200], out, 40, "Pipe"
    )
    bad = await adapter.export_flow_plot("swirl", "xy", 0, [0, 1, 0, 1], out)
    drawing = await _Adapter(_Model(doc_type=3)).export_flow_plot(
        "velocity", "xy", 0, [0, 1, 0, 1], out
    )

    assert made.data["path"] == out and made.data["unit"] == "m/s"
    assert made.data["width"] == 2 and made.data["height"] == 40
    assert made.data["min"] == 0.01 and made.data["in_fluid_fraction"] == 0.5
    assert open(out, "rb").read(8) == b"\x89PNG\r\n\x1a\n"
    part, year, request = sent[0]
    assert (part, year) == (PATH, "2025") and request["quantities"] == ["velocity"]
    assert "not 'swirl'" in bad.error
    assert "export_flow_plot works on a part" in drawing.error
