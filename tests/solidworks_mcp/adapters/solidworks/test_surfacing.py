"""Unit tests for the surfacing mixin (phase 1) against fake COM objects."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks.surfacing import (
    SolidWorksSurfacingMixin,
    body_summary,
    check_extrude,
    check_names,
    check_point,
    check_points,
    check_positive,
    check_revolve,
    check_sweep,
    helix_values,
    spline_points,
)

# ---- pure helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("points", "minimum", "problem"),
    [
        ([[0, 0, 0]], 2, "needs at least 2 points"),
        ("abc", 1, "needs at least 1 points"),
        ([[0, 0]], 1, "point 1 must be [x, y, z]"),
        ([[0, 0, float("nan")]], 1, "point 1 must be [x, y, z]"),
        ([[0, 0, True]], 1, "point 1 must be [x, y, z]"),
        ([[0, 0, 0], [0, 0, 0]], 2, "points 1 and 2 are the same point"),
    ],
)
def test_points_are_checked(points, minimum, problem) -> None:
    assert problem in check_points(points, minimum, "The curve")


def test_good_points_pass() -> None:
    assert check_points([[0, 0, 0], [1, 2, 3]], 2, "c") is None
    assert check_point([1, 2, 3], "p") is None


@pytest.mark.parametrize("value", [0, -1, "5", None, float("inf"), False])
def test_positive_rejects(value) -> None:
    assert "must be a number above 0" in check_positive(value, "d")


def test_names_are_checked() -> None:
    assert check_names(["Sketch1"], "s") is None
    assert "needs at least 2" in check_names(["a"], "profiles", 2)
    assert "needs at least 1" in check_names(["  "], "s")
    assert "needs at least 1" in check_names("Sketch1", "s")


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ((10, "up_to"), "end_condition must be one of"),
        ((0, "blind"), "depth_mm must be a number above 0"),
        ((10, "mid_plane", 5), "cannot be used with a mid_plane"),
        ((10, "blind", -1), "depth2_mm must be a number above 0"),
    ],
)
def test_extrude_inputs(args, problem) -> None:
    assert problem in check_extrude(*args)


def test_extrude_and_revolve_pass() -> None:
    assert check_extrude(10, "blind", 5) is None
    assert check_extrude(10, "mid_plane") is None
    assert check_revolve(360) is None
    assert "angle_deg" in check_revolve(0)
    assert "angle_deg" in check_revolve(361)


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            ("pitch_and_revolutions", None, 10, 5),
            {"height_mm": 50, "pitch_mm": 10, "revolutions": 5},
        ),
        (
            ("height_and_revolutions", 60, None, 4),
            {"height_mm": 60, "pitch_mm": 15, "revolutions": 4},
        ),
        (
            ("height_and_pitch", 50, 10, None),
            {"height_mm": 50, "pitch_mm": 10, "revolutions": 5},
        ),
    ],
)
def test_helix_sizes(args, expected) -> None:
    values, problem = helix_values(*args)
    assert problem is None
    assert values == pytest.approx(expected)


def test_helix_problems() -> None:
    assert "defined_by must be one of" in helix_values("spiral", 1, 1, 1)[1]
    values, problem = helix_values("height_and_pitch", 50, None, 5)
    assert values is None
    assert "pitch_mm" in problem and "needs it" in problem


def test_body_summary_counts_open_edges() -> None:
    box = body_summary("Knit", [400.0] * 5, [2] * 8 + [1] * 4)
    assert box == {
        "name": "Knit",
        "face_count": 5,
        "area_mm2": 2000.0,
        "edge_count": 12,
        "open_edge_count": 4,
        "closed": False,
    }
    assert body_summary("Cube", [400.0] * 6, [2] * 12)["closed"] is True
    assert body_summary("Empty", [], [])["closed"] is False


def test_spline_points() -> None:
    pts = [{"x": 0, "y": 0, "z": 5}, {"x": 10, "y": 0, "z": 5}, {"x": 5, "y": 5}]
    assert spline_points(pts, False, False) == [0, 0, 0, 0.01, 0, 0, 0.005, 0.005, 0]
    flat_3d = spline_points(pts, True, True)
    assert flat_3d[:3] == [0, 0, 0.005]
    assert flat_3d[-3:] == flat_3d[:3]  # closed: the first point repeated
    assert len(spline_points(pts + [pts[0]], True, True)) == 12  # already closed


# ---- fake COM ---------------------------------------------------------------------------


class _Face:
    def __init__(self, area_mm2: float, near: list[float] | None = None) -> None:
        self.area = area_mm2 / 1e6
        self.near = near

    def GetArea(self) -> float:
        return self.area

    def GetClosestPointOn(self, x: float, y: float, z: float) -> Any:
        return None if self.near is None else [v / 1000.0 for v in self.near]

    def Select4(self, append: bool, data: Any) -> bool:
        self.selected = data.Mark
        return True


class _Edge(_Face):
    def __init__(self, faces: int = 1, near: list[float] | None = None) -> None:
        super().__init__(0.0, near)
        self.faces = faces

    def GetTwoAdjacentFaces2(self) -> tuple:
        return (object(), object() if self.faces == 2 else None)


class _Body:
    def __init__(
        self, name: str, faces: list[_Face], edges: list[_Edge], volume_mm3=None
    ):
        self.Name = name
        self.faces = faces
        self.edges = edges
        self.volume = volume_mm3

    def GetFaces(self) -> list[_Face]:
        return self.faces

    def GetEdges(self) -> list[_Edge]:
        return self.edges

    def GetMassProperties(self, density: float) -> list[float]:
        return [0, 0, 0, self.volume / 1e9]


class _Feature:
    def __init__(self, model: _Model, name: str, kind: str) -> None:
        self.model = model
        self.Name = name
        self.kind = kind

    def GetTypeName2(self) -> str:
        return self.kind

    def GetNextFeature(self) -> Any:
        tree = self.model.tree
        index = tree.index(self)
        return tree[index + 1] if index + 1 < len(tree) else None

    def Select2(self, append: bool, mark: int) -> bool:
        self.model.selected.append((self.Name, mark, append))
        return self.model.select_ok

    def GetSpecificFeature2(self) -> Any:
        return SimpleNamespace(GetSketchSegments=lambda: self.model.segments)


class _Model:
    """A part whose builder calls add a feature (and body) when ``builds``."""

    def __init__(self) -> None:
        self.type = 1
        self.tree: list[_Feature] = []
        self.sheets: list[_Body] = []
        self.solids: list[_Body] = []
        self.selected: list[tuple[str, int, bool]] = []
        self.calls: list[tuple[str, tuple]] = []
        self.builds = True
        self.select_ok = True
        self.open_sketch = None
        self.segments = [_Face(0.0), _Face(0.0)]
        self.SelectionManager = SimpleNamespace(
            CreateSelectData=lambda: SimpleNamespace(Mark=0)
        )
        self.FeatureManager = _FeatureManager(self)
        for name in ("Sketch1", "Sketch2", "3DSketch1", "3DSketch2"):
            self.add(name, "ProfileFeature")

    def add(self, name: str, kind: str, area: float | None = None) -> None:
        self.tree.append(_Feature(self, name, kind))
        if area is not None:
            self.sheets.append(_Body(name, [_Face(area)], [_Edge(1)] * 4))

    def build(self, call: str, args: tuple, name: str, kind: str, area=None) -> Any:
        self.calls.append((call, args))
        if self.builds:
            self.add(name, kind, area)
        return None  # SOLIDWORKS returns nothing from several of these

    # IModelDoc2 members
    def FirstFeature(self) -> Any:
        return self.tree[0] if self.tree else None

    def FeatureByName(self, name: str) -> Any:
        return next((f for f in self.tree if f.Name == name), None)

    def GetActiveSketch2(self) -> Any:
        return self.open_sketch

    def ClearSelection2(self, all_: bool) -> None:
        return None

    def GetBodies2(self, kind: int, visible_only: bool) -> list[_Body]:
        return self.sheets if kind == 1 else self.solids

    def InsertPlanarRefSurface(self, *args) -> Any:
        return self.build(
            "InsertPlanarRefSurface", args, "Surface-Plane1", "Planar", 1200
        )

    def InsertLoftRefSurface2(self, *args) -> Any:
        return self.build("InsertLoftRefSurface2", args, "Surface-Loft1", "Blend", 900)

    def InsertCurveFileBegin(self) -> None:
        self.calls.append(("InsertCurveFileBegin", ()))

    def InsertCurveFilePoint(self, *args) -> None:
        self.calls.append(("InsertCurveFilePoint", args))

    def InsertCurveFileEnd(self) -> Any:
        return self.build("InsertCurveFileEnd", (), "Curve1", "CurveInFile")

    def InsertProjectedSketch2(self, *args) -> Any:
        return self.build("InsertProjectedSketch2", args, "Curve1", "RefCurve")

    def InsertCompositeCurve(self) -> Any:
        return self.build("InsertCompositeCurve", (), "CompCurve1", "CompositeCurve")

    def InsertHelix(self, *args) -> Any:
        return self.build("InsertHelix", args, "Helix/Spiral1", "Helix")


class _FeatureManager:
    def __init__(self, model: _Model) -> None:
        self.model = model

    def FeatureExtruRefSurface3(self, *args) -> Any:
        return self.model.build(
            "FeatureExtruRefSurface3", args, "Surface-Extrude1", "Extru", 6283.1853
        )

    def InsertRevolvedRefSurface(self, *args) -> Any:
        return self.model.build(
            "InsertRevolvedRefSurface", args, "Surface-Revolve1", "Revolv", 4967.3
        )

    def InsertSweepSurface3(self, *args) -> Any:
        return self.model.build(
            "InsertSweepSurface3", args, "Surface-Sweep1", "Sweep", 1884.96
        )

    def SetNetBlendCurveData(self, *args) -> None:
        self.model.calls.append(("SetNetBlendCurveData", args))

    def SetNetBlendDirectionData(self, *args) -> None:
        self.model.calls.append(("SetNetBlendDirectionData", args))

    def InsertNetBlend(self, *args) -> Any:
        return self.model.build(
            "InsertNetBlend", args, "Boundary-Surface1", "NetBlend", 2686.57
        )


class _Harness(SolidWorksSurfacingMixin):
    """The mixin plus the PyWin32Adapter members it relies on."""

    def __init__(self, model: _Model) -> None:
        self.currentModel = model

    def _handle_com_operation(self, name, operation, *args):
        try:
            data = operation(*args)
        except Exception as e:  # mirrors PyWin32Adapter._handle_com_operation
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    def _attempt(self, operation, default=None):
        try:
            return operation()
        except Exception:
            return default

    def _require_doc_type(self, allowed, operation):
        if self.currentModel.type not in allowed:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} needs an active part document",
            )
        return None


def _calls(model: _Model, name: str) -> list[tuple]:
    return [args for call, args in model.calls if call == name]


# ---- surfaces ------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_extruded_surface_reports_the_new_body() -> None:
    model = _Model()
    result = await _Harness(model).create_extruded_surface("Sketch1", 50)

    assert result.is_success, result.error
    assert result.data["feature"] == "Surface-Extrude1"
    assert result.data["feature_type"] == "Extru"
    assert result.data["new_surface_bodies"] == [
        {
            "name": "Surface-Extrude1",
            "face_count": 1,
            "area_mm2": 6283.1853,
            "edge_count": 4,
            "open_edge_count": 4,
            "closed": False,
        }
    ]
    (args,) = _calls(model, "FeatureExtruRefSurface3")
    assert args[0] is True and args[4] == 0 and args[6] == pytest.approx(0.05)
    assert model.selected == [("Sketch1", 0, False)]


@pytest.mark.asyncio
async def test_extruded_surface_both_ways_and_mid_plane() -> None:
    model = _Model()
    await _Harness(model).create_extruded_surface(
        "Sketch1", 20, reverse=True, depth2_mm=10, cap_ends=True
    )
    (args,) = _calls(model, "FeatureExtruRefSurface3")
    assert args[0] is False and args[1] is True
    assert args[7] == pytest.approx(0.01)
    assert args[18] is True and args[19] is True

    model = _Model()
    await _Harness(model).create_extruded_surface("Sketch1", 40, "mid_plane")
    assert _calls(model, "FeatureExtruRefSurface3")[0][4] == 6


@pytest.mark.asyncio
async def test_nothing_built_is_an_error() -> None:
    model = _Model()
    model.builds = False
    result = await _Harness(model).create_revolved_surface("Sketch1", 90)

    assert not result.is_success
    assert result.error == (
        "SOLIDWORKS built no revolved surface from sketch 'Sketch1' "
        "(it needs a centerline as its axis)"
    )


@pytest.mark.asyncio
async def test_revolve_arguments() -> None:
    model = _Model()
    result = await _Harness(model).create_revolved_surface(
        "Sketch1", 180, reverse=True, mid_plane=True
    )
    assert result.is_success
    assert _calls(model, "InsertRevolvedRefSurface") == [(math.pi, True, 0.0, 2)]


@pytest.mark.asyncio
async def test_input_errors_build_nothing() -> None:
    model = _Model()
    harness = _Harness(model)
    assert "depth_mm" in (await harness.create_extruded_surface("Sketch1", 0)).error
    assert "angle_deg" in (await harness.create_revolved_surface("Sketch1", 0)).error
    assert "not both" in (await harness.create_planar_surface()).error
    assert (
        "edge_points_mm"
        in (await harness.create_planar_surface(edge_points_mm=[[0, 0]])).error
    )
    assert "different" in (await harness.create_swept_surface("S", "S")).error
    assert "needs at least 2" in (await harness.create_swept_surface("S", "")).error
    assert "profiles" in (await harness.create_lofted_surface(["Sketch1"])).error
    assert (
        "guide_curves"
        in (await harness.create_lofted_surface(["Sketch1", "Sketch2"], [""])).error
    )
    assert (
        "two curves in all"
        in (await harness.create_boundary_surface(["Sketch1"])).error
    )
    assert (
        "direction2" in (await harness.create_boundary_surface(["Sketch1"], [""])).error
    )
    assert model.calls == []


@pytest.mark.asyncio
async def test_guards() -> None:
    model = _Model()
    model.type = 2
    assert (
        "needs an active part"
        in (await _Harness(model).create_extruded_surface("Sketch1", 5)).error
    )
    assert "needs an active part" in (await _Harness(model).list_surface_bodies()).error

    model = _Model()
    model.open_sketch = object()
    assert (
        "close it with exit_sketch"
        in (await _Harness(model).create_planar_surface("Sketch1")).error
    )

    model = _Model()
    assert (
        "No feature named 'Sketch9'"
        in (await _Harness(model).create_planar_surface("Sketch9")).error
    )

    model = _Model()
    model.select_ok = False
    assert (
        "Could not select 'Sketch1'"
        in (await _Harness(model).create_planar_surface("Sketch1")).error
    )


@pytest.mark.asyncio
async def test_planar_surface_from_a_sketch_and_from_edges() -> None:
    model = _Model()
    assert (await _Harness(model).create_planar_surface("Sketch1@Part1")).is_success
    assert model.selected == [("Sketch1", 0, False)]

    model = _Model()
    edge = _Edge(1, near=[20, 0, 0])
    model.sheets.append(_Body("Rev", [_Face(10.0)], [edge, _Edge(1, near=[90, 0, 0])]))
    result = await _Harness(model).create_planar_surface(edge_points_mm=[[20, 0, 0]])
    assert result.is_success
    assert edge.selected == 0


@pytest.mark.asyncio
async def test_a_pick_off_every_edge_names_the_gap() -> None:
    model = _Model()
    model.sheets.append(_Body("Rev", [], [_Edge(1, near=[20, 0, 1]), _Edge(1)]))
    result = await _Harness(model).create_planar_surface(edge_points_mm=[[20, 0, 0]])
    assert result.error == (
        "No edge passes through [20, 0, 0] mm (nearest is 1.000 mm away)"
    )

    empty = _Model()
    result = await _Harness(empty).create_planar_surface(edge_points_mm=[[1, 2, 3]])
    assert result.error == "No edge passes through [1, 2, 3] mm"


@pytest.mark.asyncio
async def test_a_picked_entity_that_will_not_select() -> None:
    model = _Model()
    edge = _Edge(1, near=[0, 0, 0])
    edge.Select4 = lambda append, data: False  # type: ignore[method-assign]
    model.sheets.append(_Body("B", [], [edge]))
    result = await _Harness(model).create_planar_surface(edge_points_mm=[[0, 0, 0]])
    assert result.error == "Could not select the picked entity"


@pytest.mark.asyncio
async def test_sweep_marks() -> None:
    model = _Model()
    result = await _Harness(model).create_swept_surface("Sketch2", "Sketch1")
    assert result.is_success
    assert model.selected == [("Sketch2", 1, False), ("Sketch1", 4, True)]
    assert len(_calls(model, "InsertSweepSurface3")[0]) == 14


@pytest.mark.asyncio
async def test_sweep_guides_and_orientation() -> None:
    model = _Model()
    edge = _Edge(1, near=[5, 7, 28])
    model.sheets.append(_Body("Surface-Imported1", [], [edge]))
    result = await _Harness(model).create_swept_surface(
        "3DSketch1",
        "Sketch1",
        guide_curves=["3DSketch2"],
        guide_edge_points_mm=[[5, 7, 28]],
        orientation="keep_normal_constant",
    )
    assert result.is_success, result.error
    assert model.selected == [
        ("3DSketch1", 1, False),
        ("Sketch1", 4, True),
        ("3DSketch2", 2, True),
    ]
    assert edge.selected == 2
    assert _calls(model, "InsertSweepSurface3")[0][1] == 1

    model.builds = False
    failed = await _Harness(model).create_swept_surface(
        "3DSketch1", "Sketch1", guide_curves=["3DSketch2"]
    )
    assert "with guides ['3DSketch2'] (follow_path)" in failed.error


@pytest.mark.parametrize(
    ("guides", "edges", "orientation", "problem"),
    [
        (None, None, "twist", "orientation must be one of"),
        ([""], None, "follow_path", "guide_curves"),
        (None, [[0, 0]], "follow_path", "guide_edge_points_mm"),
        (None, None, "follow_path_and_first_guide", "needs at least 1 guide"),
        (["G"], None, "follow_first_and_second_guide", "needs at least 2 guide"),
    ],
)
def test_sweep_inputs(guides, edges, orientation, problem) -> None:
    assert problem in check_sweep(guides, edges, orientation)
    assert check_sweep(["G"], [[0, 0, 0]], "follow_first_and_second_guide") is None


@pytest.mark.asyncio
async def test_loft_marks_and_closed() -> None:
    model = _Model()
    result = await _Harness(model).create_lofted_surface(
        ["Sketch1", "Sketch2"], ["3DSketch1"], closed=True
    )
    assert result.is_success
    assert model.selected == [
        ("Sketch1", 1, False),
        ("Sketch2", 1, True),
        ("3DSketch1", 2, True),
    ]
    assert _calls(model, "InsertLoftRefSurface2") == [(True, True, False, 1.0, 0, 0)]


@pytest.mark.asyncio
async def test_boundary_curves_and_directions() -> None:
    model = _Model()
    result = await _Harness(model).create_boundary_surface(
        ["3DSketch1", "3DSketch2"], ["Sketch1"]
    )
    assert result.is_success
    assert model.selected == [
        ("3DSketch1", 1, False),
        ("3DSketch2", 1, True),
        ("Sketch1", 2, True),
    ]
    assert _calls(model, "SetNetBlendCurveData") == [
        (0, 0, 0, 0.0, 1.0, True),
        (0, 1, 0, 0.0, 1.0, True),
        (1, 0, 0, 0.0, 1.0, True),
    ]
    (blend,) = _calls(model, "InsertNetBlend")
    assert blend[:3] == (2, 2, 1)
    assert blend[5] is False
    assert "volume_change_mm3" not in result.data


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "change"), [(1, 80), (3, -80)])
async def test_boundary_solid_volume_and_selection(kind: int, change: int) -> None:
    model = _Model()
    model.solids = [_Body("A", [], [], 120), _Body("B", [], [], 200)]
    harness = _Harness(model)

    def insert(*args):
        model.build("InsertNetBlend", args, "Blend", "NetBlend")
        model.solids[1].volume += change
        model.solids.reverse()
        return model.tree[-1]

    model.FeatureManager.InsertNetBlend = insert
    build = harness.create_boundary_boss if kind == 1 else harness.create_boundary_cut
    result = await build(["Sketch1", "Sketch2"], ["3DSketch1"])
    assert result.is_success, result.error
    assert result.data["feature"] == "Blend"
    assert result.data["feature_type"] == "NetBlend"
    assert result.data["solid_bodies"] == [
        {"name": "B", "volume_mm3": 200 + change},
        {"name": "A", "volume_mm3": 120},
    ]
    assert result.data["volume_change_mm3"] == change
    assert model.selected == [
        ("Sketch1", 1, False),
        ("Sketch2", 1, True),
        ("3DSketch1", 2, True),
    ]
    assert _calls(model, "SetNetBlendDirectionData") == [
        (d, 32, 0, False, False) for d in (0, 1)
    ]
    assert _calls(model, "InsertNetBlend") == [
        (
            kind,
            2,
            1,
            False,
            0.0001,
            True,
            True,
            True,
            True,
            False,
            -1,
            -1,
            False,
            -1,
            False,
            False,
            -1,
            False,
            -1,
            True,
        )
    ]


@pytest.mark.asyncio
async def test_boundary_solid_failures() -> None:
    model = _Model()
    harness = _Harness(model)
    curves = ["Sketch1", "Sketch2"]
    assert "two curves" in (await harness.create_boundary_boss(["Sketch1"])).error
    assert "existing solid" in (await harness.create_boundary_cut(curves)).error
    assert not model.selected and not model.calls

    def unchanged(*args):
        model.add("Boundary1", "NetBlend")
        return model.tree[-1]

    model.FeatureManager.InsertNetBlend = unchanged
    assert "volume unchanged" in (await harness.create_boundary_boss(curves)).error
    model.solids.append(_Body("Unknown", [], []))
    assert "Could not measure" in (await harness.create_boundary_cut(curves)).error


# ---- curves ------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_curve_through_points() -> None:
    model = _Model()
    pts = [[0, 0, 0], [10, 20, 30], [40, 0, 0]]
    result = await _Harness(model).create_curve_through_points(pts, closed=True)

    assert result.data["feature"] == "Curve1"
    assert result.data["new_surface_bodies"] == []
    points = _calls(model, "InsertCurveFilePoint")
    assert points[1] == pytest.approx((0.01, 0.02, 0.03))
    assert len(points) == 4 and points[-1] == points[0]


@pytest.mark.asyncio
async def test_curve_input_errors() -> None:
    harness = _Harness(_Model())
    assert (
        "at least 2 points"
        in (await harness.create_curve_through_points([[0, 0, 0]])).error
    )
    assert (
        "closed curve needs at least 3"
        in (
            await harness.create_curve_through_points([[0, 0, 0], [1, 1, 1]], True)
        ).error
    )


@pytest.mark.asyncio
async def test_projected_curve_on_a_sketch_and_on_faces() -> None:
    model = _Model()
    result = await _Harness(model).create_projected_curve("Sketch1", "Sketch2")
    assert result.is_success
    assert model.selected == [("Sketch1", 0, False), ("Sketch2", 0, True)]
    assert _calls(model, "InsertProjectedSketch2") == [(False,)]

    model = _Model()
    face = _Face(100, near=[0, 0, 0])
    model.solids.append(_Body("Block", [face], [], volume_mm3=1000))
    result = await _Harness(model).create_projected_curve(
        "Sketch1", face_points_mm=[[0, 0, 0]], reverse=True
    )
    assert result.is_success
    assert face.selected == 0
    assert _calls(model, "InsertProjectedSketch2") == [(True,)]
    assert result.data["solid_bodies"] == [{"name": "Block", "volume_mm3": 1000.0}]


@pytest.mark.asyncio
async def test_projected_curve_errors() -> None:
    harness = _Harness(_Model())
    assert "not both" in (await harness.create_projected_curve("Sketch1")).error
    assert (
        "face_points_mm"
        in (await harness.create_projected_curve("Sketch1", face_points_mm=[[1]])).error
    )


@pytest.mark.asyncio
async def test_composite_curve_selects_segments_on_mark_1() -> None:
    model = _Model()
    edge = _Edge(2, near=[5, 5, 5])
    model.solids.append(_Body("Block", [], [edge], volume_mm3=1))
    result = await _Harness(model).create_composite_curve(["3DSketch1"], [[5, 5, 5]])
    assert result.data["feature"] == "CompCurve1"
    assert [s.selected for s in model.segments] == [1, 1]
    assert edge.selected == 1


@pytest.mark.asyncio
async def test_composite_curve_errors() -> None:
    harness = _Harness(_Model())
    assert "Give sketch_names" in (await harness.create_composite_curve()).error
    assert "sketch_names" in (await harness.create_composite_curve([""])).error
    assert (
        "edge_points_mm" in (await harness.create_composite_curve(None, [[1, 2]])).error
    )
    assert "No feature named 'X'" in (await harness.create_composite_curve(["X"])).error

    model = _Model()
    model.segments = []
    assert (
        "has no sketch segments"
        in (await _Harness(model).create_composite_curve(["3DSketch1"])).error
    )


@pytest.mark.asyncio
async def test_helix() -> None:
    model = _Model()
    result = await _Harness(model).create_helix(
        "Sketch1", "height_and_pitch", height_mm=50, pitch_mm=10, start_angle_deg=90
    )
    assert result.data["revolutions"] == 5
    assert result.data["feature"] == "Helix/Spiral1"
    (args,) = _calls(model, "InsertHelix")
    assert args[4] == 2
    assert args[5:8] == pytest.approx((0.05, 0.01, 5))
    assert args[9] == pytest.approx(math.pi / 2)


@pytest.mark.asyncio
async def test_helix_errors() -> None:
    harness = _Harness(_Model())
    assert "sketch_name" in (await harness.create_helix("", pitch_mm=1)).error
    assert "revolutions" in (await harness.create_helix("Sketch1", pitch_mm=1)).error
    model = _Model()
    model.builds = False
    result = await _Harness(model).create_helix("Sketch1", pitch_mm=1, revolutions=2)
    assert "built no helix" in result.error


# ---- listing ------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_surface_bodies() -> None:
    model = _Model()
    model.sheets.append(
        _Body("Knit", [_Face(400)] * 5, [_Edge(2)] * 8 + [_Edge(1)] * 4)
    )
    model.sheets.append(_Body("Cube", [_Face(400)] * 6, [_Edge(2)] * 12))
    model.solids.append(_Body("Thicken1", [], [], volume_mm3=12880.53))

    result = await _Harness(model).list_surface_bodies()

    assert result.data["count"] == 2
    assert result.data["total_area_mm2"] == 4400.0
    assert [b["closed"] for b in result.data["surface_bodies"]] == [False, True]
    assert result.data["solid_bodies"] == [{"name": "Thicken1", "volume_mm3": 12880.53}]


@pytest.mark.asyncio
async def test_a_body_without_mass_data() -> None:
    model = _Model()
    body = _Body("Odd", [], [])
    body.GetMassProperties = lambda density: None  # type: ignore[method-assign]
    model.solids.append(body)
    result = await _Harness(model).list_surface_bodies()
    assert result.data["solid_bodies"] == [{"name": "Odd", "volume_mm3": None}]


@pytest.mark.asyncio
async def test_boundary_takes_model_edges_by_point() -> None:
    model = _Model()
    harness = _Harness(model)
    picked: list[tuple[list[float], int]] = []
    harness._sf_pick = lambda m, kind, point: ("edge", point)  # type: ignore[method-assign]
    harness._sf_select_entity = lambda m, entity, mark: picked.append(  # type: ignore[method-assign]
        (entity[1], mark)
    )
    result = await harness.create_boundary_surface([[28.4, 244.0, 16.9], "Sketch1"])
    assert result.is_success, result.error
    assert picked == [([28.4, 244.0, 16.9], 1)]
    assert model.selected == [("Sketch1", 1, True)]


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (([], None, None), "direction1 needs at least one curve"),
        ((["A"], None, None), "at least two curves"),
        ((["A", " "], None, None), "empty curve name"),
        ((["A", [1, 2]], None, None), "names or [x, y, z] edge points"),
        ((["A", "B"], None, ["sideways"]), "end_conditions must be among"),
        ((["A", "B"], None, ["none", "curvature_to_face"]), "cannot be set through"),
    ],
)
def test_check_boundary(args, problem) -> None:
    from solidworks_mcp.adapters.solidworks.surfacing import check_boundary

    assert problem in check_boundary(*args)


def test_check_boundary_accepts_none_conditions() -> None:
    from solidworks_mcp.adapters.solidworks.surfacing import check_boundary

    assert check_boundary(["A", [0, 0, 0]], ["C"], ["none", "none"]) is None
