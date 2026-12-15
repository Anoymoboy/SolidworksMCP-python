"""Unit tests for 3D arcs, butt corners and profile alignment (weldment-benchmark-gaps).

The fakes come from ``test_weldments`` (3D sketch, member builds) and
``test_weldments_members`` (reading and editing a member).
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from solidworks_mcp.adapters.solidworks.weldments import (
    END_TRIM_REFUSED,
    arc_through,
    check_3d_arc,
    check_groups,
    check_member_edit,
    check_trim_inputs,
)

from .test_weldments import _frame_sketch, _Harness, _Model, _Point, _Segment, library  # noqa: F401
from .test_weldments_members import _fakes, _member_part  # noqa: F401

# ---- pure helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("points", "problem"),
    [
        (([0, 0], [1, 0, 0], [2, 0, 0]), "start_mm must be [x, y, z]"),
        (
            ([0, 0, 0], [0, 0, 0], [2, 1, 0]),
            "start_mm and through_mm are the same point",
        ),
        (([0, 0, 0], [1, 1, 0], [1, 1, 0]), "through_mm and end_mm are the same point"),
        (([0, 0, 0], [1, 1, 0], [0, 0, 0]), "start_mm and end_mm are the same point"),
        (([0, 0, 0], [1, 1, 1], [2, 2, 2]), "lie on one line"),
    ],
)
def test_arc_points_are_checked(points, problem) -> None:
    assert problem in check_3d_arc(*points)


def test_the_benchmark_semicircle() -> None:
    start, through, end = [1700, 0, 0], [2200, 0, -500], [1700, 0, -1000]
    assert check_3d_arc(start, through, end) is None
    geometry = arc_through(start, through, end)
    assert geometry["center_mm"] == pytest.approx([1700, 0, -500])
    assert geometry["radius_mm"] == pytest.approx(500)
    assert geometry["length_mm"] == pytest.approx(math.pi * 500, abs=1e-5)


def test_an_arc_longer_than_a_semicircle() -> None:
    geometry = arc_through([10, 0, 0], [0, -10, 0], [0, 10, 0])
    assert geometry["length_mm"] == pytest.approx(1.5 * math.pi * 10, abs=1e-5)


@pytest.mark.parametrize(
    ("group", "problem"),
    [
        (
            {"segments": ["Line1"], "align_axis": "up", "align_with_segment": "Line2"},
            "is not one of",
        ),
        ({"segments": ["Line1"], "align_axis": "vertical"}, "needs align_with_segment"),
    ],
)
def test_alignment_is_checked(group, problem) -> None:
    assert problem in check_groups([group])
    change = {"group": 1, **{k: v for k, v in group.items() if k != "segments"}}
    edit_problem = check_member_edit(None, None, None, [change])
    if "needs align_with_segment" in problem:
        assert edit_problem is None  # an edit may change an existing alignment's axis
    else:
        assert problem in edit_problem


def test_butt_corners_and_alignment_pass() -> None:
    assert (
        check_groups(
            [
                {
                    "segments": ["Line1"],
                    "corner_treatment": "butt2",
                    "align_with_segment": "Line2",
                    "align_axis": "vertical",
                }
            ]
        )
        is None
    )


def test_end_trim_and_face_boundaries_are_refused() -> None:
    assert check_trim_inputs("end_trim", [[0, 0, 0]], [[1, 1, 1]], "bodies", 0) == (
        END_TRIM_REFUSED
    )
    assert check_trim_inputs("end_miter", [[0, 0, 0]], [[1, 1, 1]], "face", 0) == (
        END_TRIM_REFUSED
    )


# ---- add_3d_arc ---------------------------------------------------------------------


class _Arc:
    def __init__(self, name: str, readable: bool = True) -> None:
        self.name = name
        self.readable = readable

    def GetName(self):
        return self.name

    def _read(self, value):
        if not self.readable:
            raise RuntimeError("not readable")
        return value

    def GetLength(self):
        return self._read(math.pi * 0.5)

    def GetRadius(self):
        return self._read(0.5)

    def GetCenterPoint2(self):
        return self._read(_Point(1.7, 0.0, -0.5))


def _arc_harness(readable: bool = True, creates: bool = True) -> tuple[_Harness, list]:
    model = _Model()
    harness = _Harness(model)
    calls: list = []
    manager = model.SketchManager

    def create(*metres):
        calls.append(metres)
        return _Arc("Arc1", readable) if creates else None

    manager.Create3PointArc = create
    return harness, calls


_SEMI = ([1700, 0, 0], [2200, 0, -500], [1700, 0, -1000])


@pytest.mark.asyncio
async def test_add_3d_arc_passes_start_end_then_the_point_on_it() -> None:
    harness, calls = _arc_harness()
    assert (await harness.create_3d_sketch()).is_success
    result = await harness.add_3d_arc(*_SEMI)
    assert result.is_success, result.error
    assert calls == [(1.7, 0.0, 0.0, 1.7, 0.0, -1.0, 2.2, 0.0, -0.5)]
    assert result.data == {
        "entity_id": "Arc_1",
        "segment_name": "Arc1",
        "sketch": "3DSketch1",
        "length_mm": pytest.approx(1570.796327),
        "radius_mm": 500.0,
        "center_mm": [1700.0, 0.0, -500.0],
    }


@pytest.mark.asyncio
async def test_add_3d_arc_falls_back_to_its_own_geometry() -> None:
    harness, _calls = _arc_harness(readable=False)
    await harness.create_3d_sketch()
    data = (await harness.add_3d_arc(*_SEMI)).data
    assert data["length_mm"] == pytest.approx(1570.796327)
    assert data["radius_mm"] == 500.0
    assert data["center_mm"] == pytest.approx([1700, 0, -500])


@pytest.mark.asyncio
async def test_add_3d_arc_errors() -> None:
    harness, _calls = _arc_harness()
    assert (
        "lie on one line"
        in (await harness.add_3d_arc([0, 0, 0], [1, 1, 1], [2, 2, 2])).error
    )
    assert "call create_3d_sketch first" in (await harness.add_3d_arc(*_SEMI)).error
    await harness.create_3d_sketch()
    harness.currentSketch.is_3d = False
    assert "use add_arc" in (await harness.add_3d_arc(*_SEMI)).error
    harness, _calls = _arc_harness(creates=False)
    await harness.create_3d_sketch()
    assert "did not create the arc" in (await harness.add_3d_arc(*_SEMI)).error


@pytest.mark.asyncio
async def test_add_3d_arc_undoes_a_different_arc() -> None:
    """An arc SOLIDWORKS made longer than the three points describe is undone."""
    harness, _calls = _arc_harness()
    undone: list = []
    harness.currentModel.EditUndo2 = lambda n: undone.append(n)
    await harness.create_3d_sketch()
    long_way = ([1700, 0, 0], [2200, 0, -500], [1700, 0, -1000])
    _Arc.GetLength = lambda self: 1.5 * math.pi * 0.5  # 3/4 of the circle
    try:
        result = await harness.add_3d_arc(*long_way)
    finally:
        _Arc.GetLength = lambda self: self._read(math.pi * 0.5)
    assert "SOLIDWORKS made a different arc (length 2356.194 mm" in result.error
    assert undone == [1]


def test_arc_mismatch_skips_unreadable_values() -> None:
    from solidworks_mcp.adapters.solidworks.weldments import _arc_mismatch

    geometry = {"length_mm": 100.0, "radius_mm": 50.0}
    assert _arc_mismatch(geometry, None, "x") is None
    assert _arc_mismatch(geometry, 0.1, 0.05) is None
    assert _arc_mismatch(geometry, 0.1, 0.06) == "radius 60.000 mm, expected 50.000 mm"


# ---- butt corners and alignment when building ------------------------------------------


@pytest.mark.asyncio
async def test_butt_corners_and_alignment_are_set_on_the_group(library) -> None:  # noqa: F811
    model = _Model()
    sketch = _frame_sketch(model)
    harness = _Harness(model, library=library)
    result = await harness.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [
            {
                "segments": ["Line1", "Line2", "Line3", "Line4"],
                "corner_treatment": "butt1",
            },
            {
                "segments": ["Line5"],
                "corner_treatment": "butt2",
                "align_with_segment": "Line1",
                "align_axis": "vertical",
            },
        ],
    )
    assert result.is_success, result.error
    frame, leg = model.FeatureManager.calls[0][3]
    assert (frame.ApplyCornerTreatment, frame.CornerTreatmentType) == (True, 2)
    assert not hasattr(frame, "AlignmentVector")
    assert (leg.CornerTreatmentType, leg.AlignAxis) == (3, 2)
    assert leg.AlignmentVector is sketch.segments[0]


@pytest.mark.asyncio
async def test_alignment_defaults_to_the_horizontal_axis(library) -> None:  # noqa: F811
    model = _Model()
    _frame_sketch(model)
    harness = _Harness(model, library=library)
    await harness.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line5"], "align_with_segment": "Line1"}],
    )
    assert model.FeatureManager.calls[0][3][0].AlignAxis == 1


@pytest.mark.asyncio
async def test_an_unknown_alignment_segment_is_named(library) -> None:  # noqa: F811
    model = _Model()
    _frame_sketch(model)
    result = await _Harness(model, library=library).add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line5"], "align_with_segment": "Line9"}],
    )
    assert "'Line9' is not a segment of '3DSketch1'" in result.error


# ---- reading and editing alignment ---------------------------------------------------


class _PathSketch:
    def __init__(self, names: list[str]) -> None:
        self.segments = [_NamedSegment(n, self) for n in names]

    def GetSketchSegments(self):
        return tuple(self.segments)


class _NamedSegment(_Segment):
    def __init__(self, name: str, sketch) -> None:
        super().__init__(name)
        self.sketch = sketch

    def GetSketch(self):
        return self.sketch


@pytest.mark.asyncio
async def test_alignment_is_read_back(library) -> None:  # noqa: F811
    model = _member_part(library)
    group = model.member.data.Groups[1]
    group.AlignmentVector = _Segment("Line1")
    group.AlignAxis = 2
    result = await _Harness(model, library=library).get_structural_member(
        "square tube 2 x 2 x 0.25(1)"
    )
    groups = result.data["groups"]
    assert (groups[1]["align_with_segment"], groups[1]["align_axis"]) == (
        "Line1",
        "vertical",
    )
    assert (groups[0]["align_with_segment"], groups[0]["align_axis"]) == (None, None)


@pytest.mark.asyncio
async def test_alignment_is_edited_through_the_path_sketch(library) -> None:  # noqa: F811
    model = _member_part(library)
    path = _PathSketch(["Line1", "Line2", "Line3", "Line9"])
    model.member.data.Groups[0].Segments = (path.segments[0], path.segments[1])
    harness = _Harness(model, library=library)
    result = await harness.edit_structural_member(
        "square tube 2 x 2 x 0.25(1)",
        groups=[
            {"group": 2, "align_with_segment": "Line9", "align_axis": "vertical"},
            {"group": 1, "align_axis": "vertical"},
        ],
    )
    assert result.is_success, result.error
    second = model.member.data.Groups[1]
    assert second.AlignmentVector is path.segments[3] and second.AlignAxis == 2
    assert model.member.data.Groups[0].AlignAxis == 2

    default = await harness.edit_structural_member(
        result.data["feature"], groups=[{"group": 2, "align_with_segment": "Line2"}]
    )
    assert default.is_success and model.member.data.Groups[1].AlignAxis == 1

    missing = await harness.edit_structural_member(
        result.data["feature"], groups=[{"group": 2, "align_with_segment": "Line7"}]
    )
    assert "'Line7' is not a segment of the member's path sketch" in missing.error


@pytest.mark.asyncio
async def test_a_path_segment_without_a_sketch_is_skipped(library) -> None:  # noqa: F811
    model = _member_part(library)
    model.member.data.Groups = (SimpleNamespace(Segments=(_Segment("Line1"),)),)
    harness = _Harness(model, library=library)
    with pytest.raises(LookupError):
        harness._wm_path_segment(list(model.member.data.Groups), "Line1")
