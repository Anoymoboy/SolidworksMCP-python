"""Unit tests for plane trims, many-member miters, body mass and sketch lengths.

The fake part holds bodies whose faces are found by the nearest mm point,
and a feature manager that records the reference planes, surface cuts and
Move Face calls the mixin makes.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import features as feat
from solidworks_mcp.adapters.solidworks import weldment_corners as wc
from solidworks_mcp.adapters.solidworks import weldments as wm
from solidworks_mcp.adapters.solidworks.weldment_corners import (
    SolidWorksWeldmentCornerMixin,
    bisector_normal,
    box_corners,
    check_corner_segments,
    check_gap,
    check_plane_trim,
    corner_of,
    end_cut_depth,
    end_faces_at,
    extension_mm,
    extension_to_plane,
    length_summary,
    mass_row,
    member_axis,
    offset_point,
    plane_crosses,
    unit,
)

from .test_weldments import _FeatureManager, _Harness, _Model, _Segment, _Sketch

# ---- pure helpers -------------------------------------------------------------------


def test_unit_and_a_zero_vector() -> None:
    assert unit([3, 0, 4]) == [0.6, 0.0, 0.8]
    with pytest.raises(ValueError, match="needs length"):
        unit([0, 0, 0])


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (([], [0, 0, 0], None, None), "needs a point on each member"),
        (([[0, 0]], [0, 0, 0], None, None), "needs x, y and z"),
        (([[0, 0, 0]], None, None, None), "not both"),
        (([[0, 0, 0]], [0, 0, 0], [0, 0, 0], [0, 1, 0]), "not both"),
        (([[0, 0, 0]], [0, 0], None, None), "face_point_mm must be"),
        (([[0, 0, 0]], None, [0, 0, 0], None), "must both be"),
        (([[0, 0, 0]], None, [0, 0, 0], [0, 0, 0]), "must not be [0, 0, 0]"),
    ],
)
def test_plane_trim_inputs_are_checked(args, problem) -> None:
    assert problem in check_plane_trim(*args)


def test_good_plane_trim_inputs_pass() -> None:
    assert check_plane_trim([[0, 0, 0]], [1, 2, 3], None, None) is None
    assert check_plane_trim([[0, 0, 0]], None, [0, 0, 0], [0, 2, 0]) is None


def test_plane_crosses_a_box() -> None:
    corners = box_corners([0, 0, 0, 10, 20, 30])
    assert len(corners) == 8 and [10, 20, 30] in corners
    assert plane_crosses(corners, [0, 5, 0], [0, 1, 0])
    assert not plane_crosses(corners, [0, 25, 0], [0, 1, 0])
    assert not plane_crosses(corners, [0, 20, 0], [0, 1, 0])


def test_corner_of_finds_the_shared_point_either_way_round() -> None:
    corner, far = corner_of(
        {
            "A": ((0, 0, 0), (100, 0, 0)),
            "B": ((0, 100, 0), (0, 0, 0)),
            "C": ((0, 0, 0), (0, 0, 100)),
        }
    )
    assert corner == [0, 0, 0]
    assert far == {"A": [100, 0, 0], "B": [0, 100, 0], "C": [0, 0, 100]}
    corner, _far = corner_of(
        {"A": ((100, 0, 0), (0, 0, 0)), "B": ((0, 0, 0), (0, 50, 0))}
    )
    assert corner == [0, 0, 0]


def test_corner_of_refuses_segments_that_do_not_meet() -> None:
    with pytest.raises(ValueError, match="do not all share one end point"):
        corner_of({"A": ((0, 0, 0), (1, 0, 0)), "B": ((5, 5, 5), (6, 6, 6))})


def test_bisector_normal_points_to_the_first_member() -> None:
    normal = bisector_normal([1, 0, 0], [0, 1, 0])
    assert normal == pytest.approx([math.sqrt(0.5), -math.sqrt(0.5), 0])
    with pytest.raises(ValueError, match="same way"):
        bisector_normal([1, 0, 0], [1, 0, 0])


def test_extension_reaches_past_the_corner() -> None:
    # A 60 x 90 face 30 mm short of the corner: 30 + 2 x 108.17.
    assert extension_mm([30, -45, -30, 30, 45, 30], [0, 0, 0]) == pytest.approx(
        30 + 2 * math.dist([30, -45, -30], [30, 45, 30]), abs=1e-3
    )


@pytest.mark.parametrize(
    ("sketch", "segments", "problem"),
    [
        ("", ["A", "B"], "sketch_name is required"),
        ("3DSketch1", ["A"], "two or more"),
        ("3DSketch1", ["A", "A"], "more than once"),
    ],
)
def test_corner_segments_are_checked(sketch, segments, problem) -> None:
    assert problem in check_corner_segments(sketch, segments)
    assert check_corner_segments("3DSketch1", ["A", "B"]) is None


def test_offset_point_and_gap_check() -> None:
    assert offset_point([0, 45, 0], [0, 2, 0], 3.0) == [0.0, 48.0, 0.0]
    assert check_gap(0.0) is None and check_gap(None) is None
    assert "zero or more" in check_gap(-0.1)
    assert "zero or more" in check_gap(float("nan"))


def test_end_faces_are_the_flat_faces_across_the_axis_at_the_near_end() -> None:
    faces = [
        ([0.0, 1.0, 0.0], [-30, 30, 0, 30, 30, 500]),  # side, along the axis
        ([-0.7, 0.0, -0.7], [-30, -30, -30, 30, 30, 30]),  # angled near end
        ([0.0, 0.0, 1.0], [-30, -30, 500, 30, 30, 500]),  # far end
    ]
    assert end_faces_at(faces, [0, 0, 0], [0, 0, 1]) == [1]
    assert end_faces_at(faces[:1], [0, 0, 0], [0, 0, 1]) == []
    assert end_faces_at(faces[1:2], [0, 0, 0], [0, 0, 1]) == [0]


def test_a_square_cut_clears_the_angled_end() -> None:
    # A 45° end across x from z = -30 to z = 30: the deepest corner is at 30.
    depth = end_cut_depth([[-30, -30, -30, 30, 30, 30]], [0, 0, 0], [0, 0, 1])
    assert depth == pytest.approx(30.01)


def test_the_member_axis_is_its_longest_straight_edge() -> None:
    edges = [([0, 0, 0], [0, 0, 5]), ([0, 0, 0], [300, 0, 400])]
    assert member_axis(edges, []) == pytest.approx([0.6, 0.0, 0.8])
    assert member_axis([], [[0, 0, -2]]) == [0.0, 0.0, -1.0]
    with pytest.raises(ValueError, match="axis"):
        member_axis([], [])


def test_an_end_is_pushed_just_past_the_plane() -> None:
    # A leg's bottom face at y = 60, cut at y = 45 keeping +y: 15 mm + 1.
    box = [-30, 60, -45, 30, 60, 45]
    assert extension_to_plane(box, [0, -1, 0], [0, 45, 0], [0, 1, 0]) == 16.0
    # A 45° member reaches the plane after √2 times the gap.
    diagonal = extension_to_plane(
        [0, 0, 0, 0, 0, 0], unit([1, 0, -1]), [10, 0, 0], [-1, 0, 0]
    )
    assert diagonal == pytest.approx(10 * math.sqrt(2) + 1)
    # A face already past the plane still gets the margin.
    assert extension_to_plane(box, [0, -1, 0], [0, 90, 0], [0, 1, 0]) == 1.0
    with pytest.raises(ValueError, match="along the plane or away"):
        extension_to_plane(box, [1, 0, 0], [0, 45, 0], [0, 1, 0])


def test_rows_and_totals() -> None:
    assert mass_row("leg", 4.6, 1.7e-3, [0.1, 0.2, 0.3]) == {
        "name": "leg",
        "mass_kg": 4.6,
        "mass_g": 4600.0,
        "volume_mm3": 1700000.0,
        "center_of_mass_mm": [100.0, 200.0, 300.0],
    }
    summary = length_summary(
        [
            {"length_mm": 10.0, "construction": False},
            {"length_mm": 5.0, "construction": True},
        ]
    )
    assert summary["segment_count"] == 2
    assert summary["total_length_mm"] == 15.0
    assert summary["total_without_construction_mm"] == 10.0


# ---- fakes --------------------------------------------------------------------------


class _Surface:
    def __init__(self, planar: bool) -> None:
        self.planar = planar

    def IsPlane(self):
        return self.planar


class _Face:
    def __init__(
        self, body: _Body, at: list[float], normal, box_mm: list[float], planar=True
    ) -> None:
        self.body = body
        self.at = at
        self.Normal = normal
        self.box = [v / 1000.0 for v in box_mm]
        self.planar = planar

    def GetBody(self):
        return self.body

    def GetSurface(self):
        return _Surface(self.planar)

    def GetBox(self):
        return self.box


class _Vertex:
    def __init__(self, mm: list[float]) -> None:
        self.point = [v / 1000.0 for v in mm]

    def GetPoint(self):
        return self.point


class _Edge:
    def __init__(self, start_mm, end_mm, straight=True) -> None:
        self.start, self.end = _Vertex(start_mm), _Vertex(end_mm)
        self.straight = straight

    def GetCurve(self):
        return SimpleNamespace(IsLine=lambda: self.straight)

    def GetStartVertex(self):
        return self.start

    def GetEndVertex(self):
        return self.end


class _Body:
    def __init__(self, name: str, box_mm: list[float], volume_mm3: float) -> None:
        self.Name = name
        self.box = [v / 1000.0 for v in box_mm]
        self.volume = volume_mm3
        self.faces: list[_Face] = []
        self.edges: list[_Edge] = []

    def GetEdges(self):
        return tuple(self.edges)

    def GetBodyBox(self):
        return self.box

    def GetMassProperties(self, _density):
        return [0, 0, 0, self.volume / 1e9]

    def GetFaces(self):
        return tuple(self.faces)


class _MassProperty:
    def __init__(self) -> None:
        self.SelectedItems: Any = None
        self.recalculated = 0

    def Recalculate(self):
        self.recalculated += 1

    @property
    def _chosen(self):
        return list(self.SelectedItems or ())

    @property
    def Volume(self):
        return sum(b.volume for b in self._chosen) / 1e9

    @property
    def Mass(self):
        return self.Volume * 2700.0

    @property
    def CenterOfMass(self):
        return (0.001 * len(self._chosen), 0.0, 0.0)


class _Feature:
    def __init__(self, name: str, selectable: bool = True) -> None:
        self.Name = name
        self.selectable = selectable

    def Select2(self, append, mark):
        return self.selectable


class _CornerFeatures(_FeatureManager):
    def __init__(self, model: _CornerModel) -> None:
        super().__init__(model)
        self.plane_ok = True
        self.cut_ok = True
        self.move_ok = True
        self.planes = 0
        self.cuts: list[tuple] = []
        self.moves: list[tuple] = []

    def InsertRefPlane(self, *args):
        self.calls.append(("plane", args))
        if not self.plane_ok:
            return None
        self.planes += 1
        return object()

    def InsertCutSurface(self, flip, keep, scope, auto, bodies, error):
        self.cuts.append((flip, keep, scope, auto, list(bodies)))
        if not self.cut_ok:
            error.value = 7
            return None
        return _Feature(f"SurfaceCut{len(self.cuts)}")

    def InsertMoveFace3(self, *args):
        self.moves.append(args)
        if not self.move_ok:
            return None
        # Grow the moved face's body box outward along the face's normal.
        face = self.model.selected[-1][0] if self.model.selected else None
        normal = getattr(face, "Normal", None)
        if isinstance(normal, tuple) and hasattr(face, "body"):
            box = face.body.box
            for axis, component in enumerate(normal):
                if component < -0.5:
                    box[axis] -= args[3]
                elif component > 0.5:
                    box[axis + 3] += args[3]
        return _Feature(f"Move Face{len(self.moves)}")


class _CornerModel(_Model):
    def __init__(self, weldment: bool = True, doc_type: int = 1) -> None:
        super().__init__(doc_type)
        self.FeatureManager = _CornerFeatures(self)
        self.weldment = weldment
        self.faces: list[_Face] = []
        self.selected: list[tuple] = []
        self.hidden: list[str] = []
        self.rebuilds = 0
        self.mass = _MassProperty()
        self.Extension = SimpleNamespace(CreateMassProperty2=self._new_mass)
        self.masses: list[_MassProperty] = []

    def _new_mass(self):
        props = _MassProperty()
        self.masses.append(props)
        return props

    def add_body(self, body: _Body, *faces: tuple) -> _Body:
        self.bodies.append(body)
        for at, normal, box, *planar in faces:
            face = _Face(body, at, normal, box, *planar)
            body.faces.append(face)
            self.faces.append(face)
        return body

    def ForceRebuild3(self, _top):
        self.rebuilds += 1
        return True

    def BlankRefGeom(self):
        self.hidden.append("plane")

    def BlankSketch(self):
        self.hidden.append("sketch")


class _Picker:
    """Faces by the nearest anchor point (mm)."""

    def __init__(self, adapter) -> None:
        self.model = adapter.currentModel

    def nearest(self, getter, point):
        assert getter == "GetFaces"
        target = [v * 1000.0 for v in point]
        best = None
        for face in self.model.faces:
            distance = math.dist(face.at, target) / 1000.0
            if best is None or distance < best[1]:
                best = (face, distance)
        return best

    def select(self, entity, append, mark=0):
        self.model.selected.append((entity, append, mark))
        return True


class _CornerHarness(SolidWorksWeldmentCornerMixin, _Harness):
    def __init__(self, model) -> None:
        super().__init__(model)
        self.latest: dict[str, Any] = {
            "3DProfileFeature": _Feature("3DSketch9"),
            "RefPlane": _Feature("Plane1"),
        }

    def _sm_volume(self):
        return round(sum(b.volume for b in self.currentModel.bodies), 4)

    def _sm_latest(self, type_name):
        return self.latest[type_name]


@pytest.fixture(autouse=True)
def _fakes(monkeypatch) -> None:
    monkeypatch.setattr(feat, "_BodyEntityPicker", _Picker)
    monkeypatch.setattr(wm, "_dispatch_array", list)
    monkeypatch.setattr(wc, "_dispatch_array", list)
    monkeypatch.setattr(wc, "_out_long", lambda: SimpleNamespace(value=0))


def _legs_part() -> _CornerModel:
    """A rail (y -45..45) and a leg (y -10..700) standing on it."""
    model = _CornerModel()
    model.add_body(
        _Body("rail", [-30, -45, -500, 30, 45, 500], 1000.0),
        ([0, 45, 0], (0.0, 1.0, 0.0), [-25, 45, -500, 25, 45, 500]),
        ([0, 10, 300], (1.0, 0.0, 0.0), [0, 0, 0, 0, 0, 0], False),
    )
    model.add_body(
        _Body("leg", [-30, -10, -45, 30, 700, 45], 500.0),
        ([30, 300, 0], (1.0, 0.0, 0.0), [30, -10, -45, 30, 700, 45]),
    )
    return model


# ---- trim_members_to_plane ------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_leg_is_cut_at_the_rails_top_face() -> None:
    model = _legs_part()
    harness = _CornerHarness(model)
    result = await harness.trim_members_to_plane(
        [[30, 300, 0]], face_point_mm=[0, 45, 0]
    )
    assert result.is_success, result.error
    data = result.data
    assert data["feature"] == "SurfaceCut1" and data["plane"] == "Plane1"
    assert data["plane_point_mm"] == [0, 45, 0]
    assert data["kept_side_normal"] == [0.0, 1.0, 0.0]
    assert data["members_cut"] == 1 and data["volume_before_mm3"] == 1500.0
    assert data["members"][0]["length_mm"] == 550.8
    flip, keep, scope, auto, bodies = model.FeatureManager.cuts[0]
    assert (flip, keep, scope, auto) == (False, 0, True, False)
    assert [b.Name for b in bodies] == ["leg"]
    # The plane: a helper line along +y from (0, 45, 0), perpendicular and coincident.
    line = model.sketches["3DSketch1"].segments[0]
    assert line.start == (0.0, 0.045, 0.0) and line.end == pytest.approx((0, 0.145, 0))
    assert model.FeatureManager.calls[-1] == ("plane", (2, 0, 4, 0, 0, 0))
    assert [m for _e, _a, m in model.selected] == [0, 1]
    assert model.hidden == ["plane", "sketch"]
    assert model.SketchManager.AddToDB is False


@pytest.mark.asyncio
async def test_a_cut_by_point_and_normal_keeps_the_normal_side() -> None:
    model = _legs_part()
    result = await _CornerHarness(model).trim_members_to_plane(
        [[30, 300, 0]], point_mm=[0, 655, 0], normal=[0, -2, 0]
    )
    assert result.is_success, result.error
    assert result.data["kept_side_normal"] == [0.0, -1.0, 0.0]


@pytest.mark.asyncio
async def test_plane_trim_errors() -> None:
    harness = _CornerHarness(_legs_part())
    curved = await harness.trim_members_to_plane(
        [[30, 300, 0]], face_point_mm=[0, 10, 300]
    )
    assert "is curved" in curved.error
    missed = await harness.trim_members_to_plane(
        [[30, 300, 0]], point_mm=[0, 900, 0], normal=[0, 1, 0]
    )
    assert "does not cross the member at (30, 300, 0) mm" in missed.error
    nowhere = await harness.trim_members_to_plane(
        [[500, 500, 500]], point_mm=[0, 45, 0], normal=[0, 1, 0]
    )
    assert "No body face passes through (500, 500, 500) mm" in nowhere.error
    assert "not both" in (await harness.trim_members_to_plane([[0, 0, 0]])).error
    drawing = _CornerHarness(_CornerModel(doc_type=3))
    assert (
        "needs an active part"
        in (
            await drawing.trim_members_to_plane([[0, 0, 0]], face_point_mm=[0, 0, 0])
        ).error
    )
    plain = _CornerHarness(_CornerModel(weldment=False))
    assert (
        "is not a weldment"
        in (
            await plain.trim_members_to_plane([[0, 0, 0]], face_point_mm=[0, 0, 0])
        ).error
    )


@pytest.mark.asyncio
async def test_plane_making_failures() -> None:
    model = _legs_part()
    harness = _CornerHarness(model)
    cut = ([[30, 300, 0]],)
    kwargs = {"point_mm": [0, 45, 0], "normal": [0, 1, 0]}

    model.active = object()
    assert (
        "A sketch is open"
        in (await harness.trim_members_to_plane(*cut, **kwargs)).error
    )
    model.active = None

    model.SketchManager.creates = False
    assert "helper line" in (await harness.trim_members_to_plane(*cut, **kwargs)).error
    assert model.SketchManager.AddToDB is False
    model.SketchManager.creates = True

    model.FeatureManager.plane_ok = False
    assert (
        "cutting plane" in (await harness.trim_members_to_plane(*cut, **kwargs)).error
    )
    model.FeatureManager.plane_ok = True

    model.FeatureManager.cut_ok = False
    assert (
        "made no cut (error 7)"
        in (await harness.trim_members_to_plane(*cut, **kwargs)).error
    )
    model.FeatureManager.cut_ok = True

    harness.latest["RefPlane"] = _Feature("Plane2", selectable=False)
    model.hidden.clear()
    assert (await harness.trim_members_to_plane(*cut, **kwargs)).is_success
    assert model.hidden == ["sketch"]


def _short_leg_part(bottom_normal=(0.0, -1.0, 0.0)) -> _CornerModel:
    """A rail (top face at y = 45) and a leg whose bottom stops short, at y = 60."""
    model = _CornerModel()
    model.add_body(
        _Body("rail", [-30, -45, -500, 30, 45, 500], 1000.0),
        ([0, 45, 0], (0.0, 1.0, 0.0), [-25, 45, -500, 25, 45, 500]),
    )
    leg = model.add_body(
        _Body("leg", [-30, 60, -45, 30, 700, 45], 500.0),
        ([30, 300, 0], (1.0, 0.0, 0.0), [30, 60, -45, 30, 700, 45]),
        ([0, 60, 0], bottom_normal, [-30, 60, -45, 30, 60, 45]),
        ([0, 700, 0], (0.0, 1.0, 0.0), [-30, 700, -45, 30, 700, 45]),
    )
    leg.edges = [
        _Edge([-30, 60, -45], [30, 60, -45]),
        _Edge([-30, 60, -45], [-30, 700, -45]),
        _Edge([0, 0, 0], [0, 0, 900], straight=False),
    ]
    return model


@pytest.mark.asyncio
async def test_a_short_leg_is_extended_to_the_rail_and_cut_with_a_gap() -> None:
    model = _short_leg_part()
    result = await _CornerHarness(model).trim_members_to_plane(
        [[30, 300, 0]], face_point_mm=[0, 45, 0], extend=True, gap_mm=2.0
    )
    assert result.is_success, result.error
    data = result.data
    assert data["plane_point_mm"] == [0.0, 47.0, 0.0]
    assert data["gap_mm"] == 2.0 and data["extended"] == ["Move Face1"]
    # The bottom face moves from y = 60 to 1 mm past the cut at y = 47.
    assert model.FeatureManager.moves[0][3] == pytest.approx(0.014)
    assert model.FeatureManager.cuts[0][4][0].Name == "leg"


class _AngledLegHarness(_CornerHarness):
    def _wc_square_end(self, body, origin_mm, inward):
        made = super()._wc_square_end(body, origin_mm, inward)
        body.faces[1].Normal = (0.0, -1.0, 0.0)  # the cut leaves a square end
        return made


@pytest.mark.asyncio
async def test_an_angled_leg_end_is_squared_before_it_is_extended() -> None:
    tilted = (0.0, -math.sqrt(0.5), -math.sqrt(0.5))
    model = _short_leg_part(bottom_normal=tilted)
    result = await _AngledLegHarness(model).trim_members_to_plane(
        [[30, 300, 0]], point_mm=[0, 45, 0], normal=[0, 1, 0], extend=True
    )
    assert result.is_success, result.error
    assert result.data["extended"] == ["SurfaceCut1", "Move Face1"]


@pytest.mark.asyncio
async def test_a_short_leg_without_extend_is_refused_with_the_hint() -> None:
    result = await _CornerHarness(_short_leg_part()).trim_members_to_plane(
        [[30, 300, 0]], face_point_mm=[0, 45, 0]
    )
    assert "extend: true reaches a plane past its end" in result.error
    sideways = await _CornerHarness(_short_leg_part()).trim_members_to_plane(
        [[30, 300, 0]], point_mm=[0, 45, 0], normal=[1, 0, 0], extend=True
    )
    assert "runs along the plane or away from it" in sideways.error
    bad_gap = await _CornerHarness(_short_leg_part()).trim_members_to_plane(
        [[30, 300, 0]], face_point_mm=[0, 45, 0], gap_mm=-2
    )
    assert "gap_mm must be zero or more" in bad_gap.error


# ---- miter_corner -------------------------------------------------------------------


class _TypedSegment(_Segment):
    def __init__(self, name, start, end, kind=0) -> None:
        super().__init__(name, start, end)
        self.kind = kind

    def GetType(self):
        return self.kind


def _corner_part(**overrides: Any) -> _CornerModel:
    """Three members meeting at the origin: along +x, +y and +z (500 mm, 60 wide)."""
    model = _CornerModel()
    sketch = _Sketch("3DSketch1")
    ends = {
        "Line1": ((0, 0, 0), (0.5, 0, 0)),
        "Line2": ((0, 0.5, 0), (0, 0, 0)),
        "Line3": ((0, 0, 0), (0, 0, 0.5)),
    }
    for name, (start, end) in ends.items():
        sketch.segments.append(_TypedSegment(name, start, end, overrides.get(name, 0)))
    model.sketches[sketch.Name] = sketch
    for axis, name in enumerate(("x", "y", "z")):
        lo, hi = [-30.0] * 3, [30.0] * 3
        hi[axis] = 500.0
        body = _Body(name, [*lo, *hi], 60 * 60 * 500.0)
        end_box = [*lo, *hi]
        end_box[axis] = end_box[axis + 3] = -30.0
        normal = [0.0, 0.0, 0.0]
        normal[axis] = -1.0
        far_box = list(end_box)
        far_box[axis] = far_box[axis + 3] = 500.0
        side = [0.0, 0.0, 0.0]
        side[axis] = 250.0
        side[(axis + 1) % 3] = 30.0
        side_normal = [0.0, 0.0, 0.0]
        side_normal[(axis + 1) % 3] = 1.0
        model.add_body(
            body,
            (side, tuple(side_normal), [0, 0, 0, 0, 0, 0]),
            ([v / 2 for v in end_box[:3]], tuple(normal), end_box),
            (
                [500.0 if i == axis else 0.0 for i in range(3)],
                tuple(-v for v in normal),
                far_box,
            ),
            ([0, 0, 0], (0.0, 0.0, 1.0), [0, 0, 0, 0, 0, 0], False),
            ([0, 0, 0], None, [0, 0, 0, 0, 0, 0]),
        )
    return model


@pytest.mark.asyncio
async def test_three_members_are_extended_then_cut_by_each_bisector() -> None:
    model = _corner_part()
    harness = _CornerHarness(model)
    result = await harness.miter_corner("3DSketch1", ["Line1", "Line2", "Line3"])
    assert result.is_success, result.error
    data = result.data
    assert data["corner_mm"] == [0, 0, 0]
    assert data["features"] == [
        "Move Face1",
        "Move Face2",
        "Move Face3",
        *[f"SurfaceCut{i}" for i in range(1, 7)],
    ]
    # Each end face moves past the corner by its distance plus twice its size.
    reach = 30 + 2 * math.dist([-30, -30, -30], [-30, 30, 30])
    assert [m[3] for m in model.FeatureManager.moves] == pytest.approx(
        [reach / 1000] * 3, abs=1e-6
    )
    assert [m for _e, _a, m in model.selected][:1] == [1]
    # Pairs (1, 2), (1, 3), (2, 3): the first member keeps the normal side.
    flips = [(c[0], c[4][0].Name) for c in model.FeatureManager.cuts]
    assert flips == [
        (False, "x"),
        (True, "y"),
        (False, "x"),
        (True, "z"),
        (False, "y"),
        (True, "z"),
    ]
    assert data["corner_members"][0] == {
        "segment": "Line1",
        "volume_before_mm3": 1800000.0,
        "volume_mm3": 1800000.0,
    }
    assert model.FeatureManager.planes == 3


@pytest.mark.asyncio
async def test_miter_corner_errors() -> None:
    harness = _CornerHarness(_corner_part())
    assert "two or more" in (await harness.miter_corner("3DSketch1", ["Line1"])).error
    assert (
        "'Line9' is not a segment of '3DSketch1'"
        in (await harness.miter_corner("3DSketch1", ["Line1", "Line9"])).error
    )
    arc = _CornerHarness(_corner_part(Line2=1))
    assert (
        "'Line2' is not a straight segment"
        in (await arc.miter_corner("3DSketch1", ["Line1", "Line2"])).error
    )
    model = _corner_part()
    model.sketches["3DSketch1"].segments.append(_TypedSegment("Line4", None, None))
    model.sketches["3DSketch1"].segments.append(
        _TypedSegment("Line5", (1, 1, 1), (2, 2, 2))
    )
    harness = _CornerHarness(model)
    assert (
        "is not a straight segment"
        in (await harness.miter_corner("3DSketch1", ["Line1", "Line4"])).error
    )
    assert (
        "do not all share one end point"
        in (await harness.miter_corner("3DSketch1", ["Line1", "Line5"])).error
    )
    model.FeatureManager.move_ok = False
    assert (
        "could not extend a member"
        in (await harness.miter_corner("3DSketch1", ["Line1", "Line2"])).error
    )
    drawing = _CornerHarness(_CornerModel(doc_type=3))
    assert "needs an active part" in (await drawing.miter_corner("S", ["A", "B"])).error


@pytest.mark.asyncio
async def test_a_member_with_no_end_face_at_all_is_named() -> None:
    model = _corner_part()
    for face in model.bodies[0].faces:
        if face.Normal is not None:
            face.Normal = (0.0, math.sqrt(0.5), math.sqrt(0.5))
    result = await _CornerHarness(model).miter_corner("3DSketch1", ["Line1", "Line2"])
    assert "has no flat face to square off" in result.error


def _helper_lines(model) -> list:
    """The cutting planes' helper lines, one per helper 3D sketch, in order."""
    return [
        sketch.segments[0]
        for name, sketch in model.sketches.items()
        if name != "3DSketch1" and sketch.segments
    ]


class _SquaringHarness(_CornerHarness):
    """The first member's end is angled until a squaring cut is made."""

    def __init__(self, model) -> None:
        super().__init__(model)
        self.angled = {"x"}

    def _wc_end_face(self, body, corner_mm, direction):
        if body.Name in self.angled:
            raise LookupError("no flat end face square to its segment")
        return super()._wc_end_face(body, corner_mm, direction)

    def _wc_square_end(self, body, origin_mm, inward):
        self.angled.discard(body.Name)
        return super()._wc_square_end(body, origin_mm, inward)


@pytest.mark.asyncio
async def test_an_angled_end_is_squared_off_then_extended() -> None:
    model = _corner_part()
    harness = _SquaringHarness(model)
    result = await harness.miter_corner("3DSketch1", ["Line1", "Line2"])
    assert result.is_success, result.error
    assert result.data["squared_off"] == ["Line1"]
    # The squaring cut comes first, then the two Move Faces, then the miter.
    assert result.data["features"][:3] == ["SurfaceCut1", "Move Face1", "Move Face2"]
    # It cuts square to x, keeping the far side, just past the end face's box.
    line = _helper_lines(model)[0]
    assert line.start == pytest.approx((-0.02999, 0.0, 0.0))
    assert line.end[0] > line.start[0]


@pytest.mark.asyncio
async def test_a_gap_sets_each_member_back_half_of_it() -> None:
    model = _corner_part()
    result = await _CornerHarness(model).miter_corner(
        "3DSketch1", ["Line1", "Line2"], gap_mm=3.0
    )
    assert result.is_success, result.error
    assert result.data["gap_mm"] == 3.0
    # Two planes, one for each side of the gap.
    assert model.FeatureManager.planes == 2
    helper = [line.start for line in _helper_lines(model)]
    half = 1.5 / math.sqrt(2) / 1000.0
    assert helper[0] == pytest.approx((half, -half, 0.0))
    assert helper[1] == pytest.approx((-half, half, 0.0))
    bad = await _CornerHarness(_corner_part()).miter_corner(
        "3DSketch1", ["Line1", "Line2"], gap_mm=-1.0
    )
    assert "gap_mm must be zero or more" in bad.error


@pytest.mark.asyncio
async def test_a_part_without_bodies_has_nothing_near() -> None:
    model = _CornerModel()
    harness = _CornerHarness(model)
    with pytest.raises(LookupError, match="no bodies"):
        harness._wc_body_near([0, 0, 0])


def test_a_callable_normal_is_read() -> None:
    model = _corner_part()
    for face in model.bodies[0].faces:
        if face.Normal is not None:
            normal = face.Normal
            face.Normal = lambda n=normal: n
    face = _CornerHarness(model)._wc_end_face(model.bodies[0], [0, 0, 0], [1.0, 0, 0])
    assert face.at == [-15.0, -15.0, -15.0]


# ---- get_body_mass_properties ---------------------------------------------------------


@pytest.mark.asyncio
async def test_every_body_and_the_total() -> None:
    model = _legs_part()
    result = await _CornerHarness(model).get_body_mass_properties()
    assert result.is_success, result.error
    rows = result.data["bodies"]
    assert [r["name"] for r in rows] == ["rail", "leg"]
    assert rows[0]["mass_g"] == pytest.approx(2.7)
    assert rows[0]["center_of_mass_mm"] == [1.0, 0.0, 0.0]
    assert result.data["total"]["volume_mm3"] == pytest.approx(1500.0)
    assert result.data["total"]["center_of_mass_mm"] == [2.0, 0.0, 0.0]
    assert all(m.recalculated == 1 for m in model.masses)
    assert model.rebuilds == 1


@pytest.mark.asyncio
async def test_one_body_by_a_point() -> None:
    model = _legs_part()
    result = await _CornerHarness(model).get_body_mass_properties([[30, 300, 0]])
    assert [r["name"] for r in result.data["bodies"]] == ["leg"]
    assert result.data["total"]["mass_g"] == pytest.approx(1.35)
    # SOLIDWORKS keeps the last selection for later mass readings: every body.
    assert [b.Name for b in model.masses[-1].SelectedItems] == ["rail", "leg"]


@pytest.mark.asyncio
async def test_body_mass_errors() -> None:
    assert (
        "no solid bodies"
        in (await _CornerHarness(_CornerModel()).get_body_mass_properties()).error
    )
    harness = _CornerHarness(_legs_part())
    assert (
        "needs x, y and z" in (await harness.get_body_mass_properties([[1, 2]])).error
    )
    drawing = _CornerHarness(_CornerModel(doc_type=3))
    assert "needs an active part" in (await drawing.get_body_mass_properties()).error


# ---- get_sketch_lengths -------------------------------------------------------------


class _LengthSegment(_Segment):
    def __init__(self, name, metres, kind, construction=False) -> None:
        super().__init__(name)
        self.metres = metres
        self.kind = kind
        self.ConstructionGeometry = construction

    def GetLength(self):
        return self.metres

    def GetType(self):
        if self.kind is None:
            raise RuntimeError("no type")
        return self.kind


@pytest.mark.asyncio
async def test_sketch_lengths_and_totals() -> None:
    model = _CornerModel()
    sketch = _Sketch("3DSketch1")
    sketch.segments = [
        _LengthSegment("Line1", 1.7, 0),
        _LengthSegment("Arc1", math.pi * 0.5, 1),
        _LengthSegment("Line2", 0.1, 0, construction=True),
        _LengthSegment("Text1", 0.0, 99),
        _LengthSegment("Odd1", 0.0, None),
    ]
    model.sketches[sketch.Name] = sketch
    result = await _CornerHarness(model).get_sketch_lengths("3DSketch1")
    assert result.is_success, result.error
    data = result.data
    assert [s["type"] for s in data["segments"]] == [
        "line",
        "arc",
        "line",
        "other",
        "other",
    ]
    assert data["total_length_mm"] == pytest.approx(1700 + 1570.796327 + 100, abs=1e-5)
    assert data["total_without_construction_mm"] == pytest.approx(3270.796327, abs=1e-5)
    missing = await _CornerHarness(model).get_sketch_lengths("Sketch9")
    assert "'Sketch9' not found" in missing.error
    drawing = _CornerHarness(_CornerModel(doc_type=3))
    assert "needs an active part" in (await drawing.get_sketch_lengths("S")).error


def test_out_long_is_a_by_reference_long(monkeypatch) -> None:
    monkeypatch.undo()  # the real helper, not the autouse stand-in
    pythoncom = pytest.importorskip("pythoncom")
    variant = wc._out_long()
    assert variant.varianttype == pythoncom.VT_BYREF | pythoncom.VT_I4
