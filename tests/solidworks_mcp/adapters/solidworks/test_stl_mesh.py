"""STL geometry and format checks without SolidWorks."""

import struct
from pathlib import Path

import pytest

from solidworks_mcp.adapters.solidworks.stl_mesh import measure, write_box


@pytest.mark.parametrize("binary", [True, False])
@pytest.mark.parametrize("units", ["mm", "in", "cm", "m"])
def test_box(tmp_path, binary, units):
    path = tmp_path / "out" / "box.stl"
    write_box(path, units, binary)
    raw = path.read_bytes()
    if binary:
        assert len(raw) == 84 + 12 * 50
        path.write_bytes(b"solid" + raw[5:])
    else:
        assert raw.startswith(b"solid mock")
        path.write_bytes(raw + raw)
    result = measure(path, units, 20000 if binary else 40000)
    assert result["triangles"] == (12 if binary else 24)
    assert result["stl_volume_mm3"] == pytest.approx(24000 if binary else 48000)
    assert result["volume_error_pct"] == pytest.approx(20)
    assert "volume_error_pct" not in measure(path, units, None)
    assert result["bounding_box_mm"] == pytest.approx([60, 40, 10])
    assert result["min_mm"] == [0, 0, 0]
    assert result["max_mm"] == pytest.approx([60, 40, 10])


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"solid mock\nendsolid",
        b"x" * 80 + struct.pack("<I", 2) + bytes(50),
        b"solid bad",
        b"solid\nfacet normal 0 0 1",
        b"solid\nfacet normal 0 0 1\nouter loop",
        b"solid\nfacet normal 0 0 1\nouter loop\n" + b"vertex 0 0 0\n" * 3,
        bytes(80) + struct.pack("<I12fH", 1, float("nan"), *([0] * 12)),
    ],
)
def test_bad_stl(tmp_path, raw):
    path = tmp_path / "bad.stl"
    path.write_bytes(raw)
    with pytest.raises(ValueError, match="STL readback failed"):
        measure(path, "mm", None)


def test_read_stl_gives_count_and_volume_in_mm(tmp_path: Path) -> None:
    from solidworks_mcp.adapters.solidworks.stl_mesh import read_stl

    path = tmp_path / "box.stl"
    write_box(path, "mm", binary=True)
    data = read_stl(str(path))
    assert data["triangle_count"] == 12
    assert data["volume_mm3"] == pytest.approx(24000.0)
    assert data["solid_bodies"] is None and data["surface_bodies"] is None
