"""Real-SolidWorks checks: the weldment full benchmark gaps (weldment-full-benchmark-gaps).

Each test replays one benchmark question that needed a workaround before this
change, on a copy of the benchmark's part file, with only the new options:

- Q9: ``miter_corner`` with ``gap_mm: 3`` on top rails already mitred with a
  3 mm gap. The leg is 240,457.50 mm³ (649.24 g in 1060 Alloy).
- Q11: the 72 × 46 diagonal cut 4 mm off both rails by
  ``trim_members_to_plane`` with ``extend`` and ``gap_mm``: 672 mm² ×
  463√2 mm = 440,012.75 mm³.
- Q17: ``pierce_point: bottom_mid`` and the 180° edit that once failed with
  "Groups can not be set". The legs' centres of mass are (445.17, -1061.19)
  and (584.20, -1684.46) in x and z.
- Q21 and Q22: ``manage_cut_list`` with ``automatic`` lists the cut list,
  where the end brace's folder (Cut-List-Item3) holds four bodies, and
  ``view_type: isometric`` places an isometric view whose cut list
  table shows 533.4.

The benchmark files are not in the repository. They are read from
``SOLIDWORKS_MCP_WELDMENT_BENCHMARK_DIR`` (default ``~/Documents/SolidWorks/weldment benchmark``);
a test whose file is missing is skipped.
"""

from __future__ import annotations

import math
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

_BENCHMARK_DIR = Path(
    os.environ.get(
        "SOLIDWORKS_MCP_WELDMENT_BENCHMARK_DIR",
        os.path.expanduser(r"~/Documents/SolidWorks/weldment benchmark"),
    )
)


def _copy(name: str, tmp_path: Path, scratch: Any) -> str:
    """Copy one benchmark file into ``tmp_path`` (skip when it is missing)."""
    source = _BENCHMARK_DIR / name
    if not source.is_file():
        pytest.skip(f"benchmark file {name} not found in {_BENCHMARK_DIR}")
    target = tmp_path / name
    shutil.copyfile(source, target)
    scratch.written_files.append(str(target))
    return str(target)


async def _open(adapter: Any, path: str) -> None:
    opened = await adapter.open_model(path)
    assert opened.is_success, opened.error


async def _volume_at(adapter: Any, point: list[float]) -> float:
    result = await adapter.get_body_mass_properties([point])
    assert result.is_success, result.error
    return float(result.data["total"]["volume_mm3"])


@pytest.mark.asyncio
@pytest.mark.timeout(600)
async def test_q9_three_way_miter_with_gap_on_mitred_rails(scratch, tmp_path):
    adapter = scratch.adapter
    await _open(adapter, _copy("B.SLDPRT", tmp_path, scratch))
    frame = await adapter.add_structural_member(
        "3DSketch1",
        "Benchmark",
        "WLDM2C",
        "WLDM2C",
        [
            {
                "segments": ["Line1", "Line2", "Line3", "Line4"],
                "corner_treatment": "miter",
                "gap_within_group_mm": 3,
            },
            {
                "segments": ["Line5", "Line6", "Line7", "Line8"],
                "corner_treatment": "none",
            },
            {
                "segments": ["Line26", "Line27", "Line28", "Line29"],
                "corner_treatment": "none",
            },
        ],
    )
    assert frame.is_success, frame.error
    corner = await adapter.miter_corner("3DSketch1", ["Line3", "Line4", "Line7"], 3.0)
    assert corner.is_success, corner.error
    assert corner.data["gap_mm"] == 3.0
    assert len(corner.data["squared_off"]) == 2
    assert await _volume_at(adapter, [18.5, 300, -1400]) == pytest.approx(
        240457.50, abs=0.05
    )


@pytest.mark.asyncio
@pytest.mark.timeout(600)
async def test_q11_diagonal_end_trim_with_extend_and_gap(scratch, tmp_path):
    adapter = scratch.adapter
    await _open(adapter, _copy("B.SLDPRT", tmp_path, scratch))
    member = await adapter.add_structural_member(
        "3DSketch1",
        "Benchmark",
        "WLDM1C",
        "WLDM1C",
        [{"segments": ["Line13"], "corner_treatment": "none", "rotation_deg": 90}],
    )
    assert member.is_success, member.error
    diagonal = [-746, 623, -254]
    for point, normal in (
        ([-977.5 - 4, 600, 0], [1, 0, 0]),
        ([-500, 600, -22.5 + 4], [0, 0, -1]),
    ):
        trim = await adapter.trim_members_to_plane(
            [diagonal], point_mm=point, normal=normal, extend=True, gap_mm=4.0
        )
        assert trim.is_success, trim.error
        assert trim.data["extended"]
    expected = 672.0 * 463.0 * math.sqrt(2.0)
    assert await _volume_at(adapter, diagonal) == pytest.approx(expected, abs=0.05)


async def _leg_centres(adapter: Any) -> list[list[float]]:
    bodies = await adapter.get_body_mass_properties()
    assert bodies.is_success, bodies.error
    return sorted(
        [round(b["center_of_mass_mm"][0], 2), round(b["center_of_mass_mm"][2], 2)]
        for b in bodies.data["bodies"]
        if "Structural Member1" not in b["name"]
    )


@pytest.mark.asyncio
@pytest.mark.timeout(600)
async def test_q17_pierce_point_and_rotation_edit(scratch, tmp_path):
    adapter = scratch.adapter
    await _open(adapter, _copy("D3.SLDPRT", tmp_path, scratch))
    legs = await adapter.add_structural_member(
        "3DSketch1",
        "Benchmark",
        "WLDM1C",
        "WLDM1C",
        [
            {
                "segments": ["Line20"],
                "corner_treatment": "none",
                "align_with_segment": "Line15",
                "align_axis": "vertical",
            },
            {
                "segments": ["Line19"],
                "corner_treatment": "none",
                "align_with_segment": "Line8",
                "align_axis": "vertical",
            },
        ],
        "bottom_mid",
    )
    assert legs.is_success, legs.error
    assert legs.data["pierce_point_mm"] is not None
    edited = await adapter.edit_structural_member(
        legs.data["feature"],
        groups=[
            {"group": 1, "rotation_deg": 180.0},
            {"group": 2, "rotation_deg": 180.0},
        ],
    )
    assert edited.is_success, edited.error
    assert [g["rotation_deg"] for g in edited.data["groups"]] == [180.0, 180.0]
    centres = await _leg_centres(adapter)
    assert centres == [
        pytest.approx([445.17, -1061.19], abs=0.01),
        pytest.approx([584.20, -1684.46], abs=0.01),
    ]


@pytest.mark.asyncio
@pytest.mark.timeout(600)
async def test_q21_q22_cut_list_and_isometric_view(scratch, tmp_path):
    adapter = scratch.adapter
    part = _copy("E_Q21.SLDPRT", tmp_path, scratch)
    template = _BENCHMARK_DIR / "cut list.sldwldtbt"
    if not template.is_file():
        pytest.skip(f"cut list template not found in {_BENCHMARK_DIR}")
    await _open(adapter, part)
    cut_list = await adapter.manage_cut_list(automatic=True, automatic_update=True)
    assert cut_list.is_success, cut_list.error
    assert cut_list.data["note"] is None
    # Q21: the end brace's folder holds four bodies.
    quantities = {f["name"]: f["quantity"] for f in cut_list.data["folders"]}
    assert quantities.get("Cut-List-Item3") == 4, quantities
    assert (await adapter.save_file()).is_success

    assert (await adapter.create_drawing()).is_success
    view = await adapter.create_drawing_view(
        {
            "model_path": part,
            "view_type": "isometric",
            "position_x": 300,
            "position_y": 180,
            "scale": 0.1,
        }
    )
    assert view.is_success, view.error
    assert "iso" in str(view.data["orientation"]).lower()
    table = await adapter.insert_weldment_cut_list(view.data["name"], str(template))
    assert table.is_success, table.error
    cells = " ".join(str(c) for row in table.data["rows"] for c in row)
    assert "533.4" in cells
