"""Unit tests for a structural member's pierce point (weldment-full-benchmark-gaps D5).

The fake member owns a profile sketch (a 46 x 72 rectangle, or a pipe's
circle) whose points and arcs are read in metres, and feature data with a
``LocateProfilePoint``. Adding a point to the sketch goes through
``EditSketch`` and ``SketchManager.CreatePoint``, which must run with
``AddToDB`` on (without it SOLIDWORKS snaps the point to an edge).
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks.weldments import (
    check_member_edit,
    check_pierce_point,
    pierce_uv,
)

from .test_weldments import _frame_sketch, _Harness, library  # noqa: F401
from .test_weldments_members import _fakes, _Member, _MemberModel, _Sub  # noqa: F401


class _Point:
    def __init__(self, u_mm: float, v_mm: float) -> None:
        self.X, self.Y = u_mm / 1000.0, v_mm / 1000.0


class _Arc:
    def __init__(self, radius_mm: float) -> None:
        self.radius = radius_mm / 1000.0

    def GetRadius(self):
        return self.radius

    def GetCenterPoint2(self):
        return _Point(0.0, 0.0)  # a sketch point, which cannot be indexed


class _Line:
    """A line: it has no radius, so the box comes from its points."""


class _ProfileSketch:
    def __init__(self, points: list[_Point], segments: list[Any]) -> None:
        self.points = points
        self.segments = segments

    def GetSketchPoints2(self):
        return tuple(self.points)

    def GetSketchSegments(self):
        return tuple(self.segments)


class _ProfileSub(_Sub):
    def __init__(self, subs: list[Any], sketch: _ProfileSketch) -> None:
        super().__init__(subs, "ProfileFeature")
        self.sketch = sketch

    def GetSpecificFeature2(self):
        return self.sketch


def _rectangle() -> _ProfileSketch:
    corners = [(-23, -36), (23, -36), (23, 36), (-23, 36), (0, 0)]
    return _ProfileSketch([_Point(u, v) for u, v in corners], [_Line()] * 4)


def _pipe() -> _ProfileSketch:
    return _ProfileSketch([_Point(0, 0)], [_Arc(16.0), _Arc(10.0)])


class _PiercedMember(_Member):
    def __init__(self, path: str, sketch: _ProfileSketch) -> None:
        super().__init__(path)
        self.sketch = sketch
        self.subs[1] = _ProfileSub(self.subs, sketch)
        self.data.LocateProfilePoint = sketch.points[-1] if sketch.points else None


class _SketchManager:
    def __init__(self, model: _PiercedModel) -> None:
        self.model = model
        self.AddToDB = False
        self.created: list[tuple[float, float, bool]] = []
        self.inserted = 0

    def CreatePoint(self, x, y, z):
        self.created.append((x, y, self.AddToDB))
        if not self.model.creates:
            return None
        if self.model.keeps_points:
            self.model.member.sketch.points.append(_Point(x * 1000.0, y * 1000.0))
        return object()

    def InsertSketch(self, _update):
        self.inserted += 1


class _PiercedModel(_MemberModel):
    def __init__(self, member: _PiercedMember) -> None:
        super().__init__(member)
        self.SketchManager = _SketchManager(self)
        self.creates = True
        self.keeps_points = True
        self.edited = 0

    def EditSketch(self):
        self.edited += 1


def _pierced_part(library: str, sketch: _ProfileSketch | None = None) -> _PiercedModel:  # noqa: F811
    path = f"{library}\\ansi inch\\square tube.sldlfp".replace("/", "\\")
    return _PiercedModel(_PiercedMember(path, sketch or _rectangle()))


# ---- pure helpers -------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "center", "bottom_mid", [0, -36], (1.5, 2)])
def test_good_pierce_points_pass(value) -> None:
    assert check_pierce_point(value) is None


@pytest.mark.parametrize("value", ["middle", [1, 2, 3], ["a", "b"], 5])
def test_bad_pierce_points_are_named(value) -> None:
    assert "pierce_point must be one of" in check_pierce_point(value)


def test_a_pierce_point_is_found_in_the_outline_box() -> None:
    box = (-23.0, -36.0, 23.0, 36.0)
    assert pierce_uv("bottom_mid", box) == (0.0, -36.0)
    assert pierce_uv("top_right", box) == (23.0, 36.0)
    assert pierce_uv("left_mid", box) == (-23.0, 0.0)
    assert pierce_uv([10, 20], box) == (10.0, 20.0)
    assert pierce_uv("center", box) is None and pierce_uv(None, box) is None
    with pytest.raises(ValueError, match=r"\[500, 0\] is outside the profile"):
        pierce_uv([500, 0], box)


def test_an_edit_may_change_only_the_pierce_point() -> None:
    assert check_member_edit(None, None, None, [], "bottom_mid") is None
    assert "pierce_point must be one of" in check_member_edit(
        None, None, None, [], "nowhere"
    )


# ---- the member ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_short_side_midpoint_is_added_then_pierced(library) -> None:  # noqa: F811
    """Benchmark Q17: WLDM1C legs pierced at the midpoint of a short side."""
    model = _pierced_part(library)
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", pierce_point="bottom_mid"
    )
    assert result.is_success, result.error
    assert result.data["pierce_point_mm"] == [0.0, -36.0]
    # The point was added with AddToDB on, inside an EditSketch, then closed.
    assert model.SketchManager.created == [(0.0, -0.036, True)]
    assert model.SketchManager.AddToDB is False
    assert model.edited == 1 and model.SketchManager.inserted == 1
    located = model.member.data.LocateProfilePoint
    assert (located.X, located.Y) == (0.0, -0.036)
    # Only the pierce point changed: no group or profile edit was committed.
    assert len(model.member.modified) == 1


@pytest.mark.asyncio
async def test_a_corner_that_is_already_a_point_is_used_as_it_is(library) -> None:  # noqa: F811
    model = _pierced_part(library)
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)",
        groups=[{"group": 1, "rotation_deg": 180}],
        pierce_point="bottom_left",
    )
    assert result.is_success, result.error
    assert result.data["pierce_point_mm"] == [-23.0, -36.0]
    assert model.SketchManager.created == []
    # The group edit and the pierce point are two commits.
    assert len(model.member.modified) == 2


@pytest.mark.asyncio
async def test_a_pipe_profile_is_boxed_by_its_circle(library) -> None:  # noqa: F811
    model = _pierced_part(library, _pipe())
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", pierce_point="top_mid"
    )
    assert result.is_success, result.error
    assert result.data["pierce_point_mm"] == [0.0, 16.0]


@pytest.mark.asyncio
async def test_center_points_at_the_profile_origin(library) -> None:  # noqa: F811
    model = _pierced_part(library)
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", pierce_point="center"
    )
    assert result.is_success, result.error
    assert result.data["pierce_point_mm"] == [0.0, 0.0]


@pytest.mark.asyncio
async def test_pierce_point_failures(library) -> None:  # noqa: F811
    name = "square tube 2 x 2 x 0.25(1)"

    model = _pierced_part(library)
    model.member.subs[1].selectable = False
    result = await _Harness(model, library=library).edit_structural_member(
        name, pierce_point="bottom_mid"
    )
    assert "would not select the member's profile sketch" in result.error

    model = _pierced_part(library)
    model.creates = False
    result = await _Harness(model, library=library).edit_structural_member(
        name, pierce_point="bottom_mid"
    )
    assert "did not add the pierce point" in result.error
    assert model.SketchManager.AddToDB is False

    model = _pierced_part(library)
    model.keeps_points = False
    result = await _Harness(model, library=library).edit_structural_member(
        name, pierce_point="bottom_mid"
    )
    assert "is not in the profile sketch after it was added" in result.error

    model = _pierced_part(library)
    model.member.modify_ok = False
    result = await _Harness(model, library=library).edit_structural_member(
        name, pierce_point="bottom_left"
    )
    assert "refused the member's new pierce point" in result.error
    assert model.member.data.released == 1

    model = _pierced_part(library)
    result = await _Harness(model, library=library).edit_structural_member(
        name, pierce_point=[500, 0]
    )
    assert "is outside the profile" in result.error

    model = _pierced_part(library, _ProfileSketch([], []))
    result = await _Harness(model, library=library).edit_structural_member(
        name, pierce_point="bottom_mid"
    )
    assert "profile sketch has no points" in result.error

    model = _pierced_part(library)
    model.member.subs[:] = [model.member.subs[0]]
    result = await _Harness(model, library=library).edit_structural_member(
        name, pierce_point="bottom_mid"
    )
    assert "has no profile sketch to pierce" in result.error


@pytest.mark.asyncio
async def test_an_unset_pierce_point_reads_back_as_none(library) -> None:  # noqa: F811
    model = _pierced_part(library)
    model.member.data.LocateProfilePoint = None
    result = await _Harness(model, library=library).get_structural_member(
        "square tube 2 x 2 x 0.25(1)"
    )
    assert result.data["pierce_point_mm"] is None


@pytest.mark.asyncio
async def test_a_new_member_is_pierced_after_it_is_built(library) -> None:  # noqa: F811
    model = _pierced_part(library)
    _frame_sketch(model)
    result = await _Harness(model, library=library).add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line5"]}],
        "bottom_mid",
    )
    assert result.is_success, result.error
    assert result.data["pierce_point_mm"] == [0.0, -36.0]
    bad = await _Harness(model, library=library).add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line5"]}],
        "nowhere",
    )
    assert "pierce_point must be one of" in bad.error


@pytest.mark.asyncio
@pytest.mark.parametrize("deletes", [True, False])
async def test_a_new_member_that_cannot_be_pierced_is_removed(library, deletes) -> None:  # noqa: F811
    """The error used to leave the member behind, so a retry built a second."""
    model = _pierced_part(library)
    _frame_sketch(model)
    name = model.member.Name
    chosen: list[bool] = []
    model.member.Select2 = lambda append, _mark: chosen.append(append) or True

    def _delete() -> None:
        if deletes and chosen:
            model.member = None

    model.EditDelete = _delete
    result = await _Harness(model, library=library).add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line5"]}],
        [500, 0],
    )
    assert "is outside the profile" in result.error
    if deletes:
        assert "The new member was removed" in result.error
    else:
        assert f"The new member {name!r} is still in the tree" in result.error


@pytest.mark.asyncio
async def test_a_centred_new_member_is_not_touched(library) -> None:  # noqa: F811
    model = _pierced_part(library)
    _frame_sketch(model)
    result = await _Harness(model, library=library).add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line5"]}],
        "center",
    )
    assert result.is_success, result.error
    assert result.data["pierce_point_mm"] is None
    assert model.member.modified == []
