"""Unit tests for the full-benchmark surfacing mixin against fake COM objects."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import (
    surface_extras,
    surface_faces,
    surface_full,
)
from solidworks_mcp.adapters.solidworks.surface_full import (
    SolidWorksSurfaceFullMixin,
    below_box,
    check_cavity,
    check_ruled,
    ruled_angle,
)

from .test_surface_extras import _Harness as _ExtrasHarness
from .test_surface_extras import _Model as _ExtrasModel
from .test_surface_extras import _Transform
from .test_surfacing import _calls

# ---- pure helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (([], "sweep", 10, None, 0), "edge_points_mm"),
        (([[0, 0, 0]], "sideways", 10, None, 0), "ruled_type must be one of"),
        (([[0, 0, 0]], "sweep", 0, None, 0), "distance_mm"),
        (([[0, 0, 0]], "tapered_to_vector", 10, None, 30), "needs a reference_plane"),
        (([[0, 0, 0]], "sweep", 10, None, 180), "angle_deg"),
    ],
)
def test_ruled_inputs(args, problem) -> None:
    assert problem in check_ruled(*args)


def test_good_ruled_inputs_and_angle() -> None:
    assert check_ruled([[0, 0, 0]], "tapered_to_vector", 70, "Top Plane", 30) is None
    assert ruled_angle(30, False) == 30 and ruled_angle(30, True) == 210


def test_cavity_inputs_and_box() -> None:
    assert check_cavity(100, "y") is None
    assert "level_mm" in check_cavity("high", "y")
    assert "level_mm" in check_cavity(True, "y")
    assert "axis" in check_cavity(100, "w")
    # base centre 10 m below the level, rising along y to the level
    assert below_box(100, "y") == [
        0.0,
        0.1 - 10.0,
        0.0,
        0.0,
        1.0,
        0.0,
        10.0,
        10.0,
        10.0,
    ]


# ---- fakes --------------------------------------------------------------------------


class _P:
    def __init__(self, x: float, y: float) -> None:
        self.X, self.Y, self.Z = x / 1000, y / 1000, 0.0


class _Seg:
    def __init__(self, kind: int, length: float, construction: Any = False, **pts: Any):
        self.kind, self.length, self.ConstructionGeometry = kind, length, construction
        self.pts = pts

    def GetType(self) -> int:
        return self.kind

    def GetLength(self) -> float:
        return self.length / 1000

    def GetStartPoint2(self) -> Any:
        return self.pts["start"]

    def GetEndPoint2(self) -> Any:
        return self.pts["end"]

    def GetCenterPoint2(self) -> Any:
        return self.pts["center"]

    def GetRadius(self) -> float:
        return self.pts["radius"] / 1000

    def GetMajorPoint2(self) -> Any:
        return self.pts["major"]

    def GetMinorPoint2(self) -> Any:
        return self.pts["minor"]

    def GetPoints2(self) -> list[Any]:
        return self.pts["fit"]


def _segments() -> list[_Seg]:
    return [
        _Seg(0, 10, start=_P(0, 0), end=_P(10, 0)),
        _Seg(0, 5, construction=lambda: True, start=_P(0, 0), end=_P(0, 5)),
        _Seg(1, 15.7, start=_P(10, 0), end=_P(0, 10), center=_P(0, 0), radius=10),
        _Seg(
            2,
            211.8,
            start=_P(45, 40),
            end=_P(45, 40),
            center=_P(0, 40),
            major=_P(45, 40),
            minor=_P(0, 60),
        ),
        _Seg(3, 30, fit=[_P(0, 0), _P(10, 5), _P(20, 0)]),
        _Seg(3, 0, fit=[]),
        _Seg(9, 1, start=_P(0, 0), end=_P(1, 0)),
    ]


class _Ruled:
    def __init__(self) -> None:
        self.Type, self.Distance, self.Angle = 0, 0.0, 0.0

    def AccessSelections(self, model: Any, component: Any) -> bool:
        return True


class _Model(_ExtrasModel):
    def __init__(self) -> None:
        super().__init__()
        self.add("Top Plane", "RefPlane")
        self.ruled = _Ruled()
        self.modify_ruled = True
        sketch = SimpleNamespace(
            GetSketchSegments=_segments,
            Is3D=lambda: False,
            GetConstrainedStatus=lambda: 3,
            ModelToSketchTransform=_Transform(),
        )
        self.FeatureByName("Sketch1").GetSpecificFeature2 = lambda: sketch
        self.FeatureManager.InsertRuledSurfaceFromEdge2 = self._ruled

    def _ruled(self, *args) -> Any:
        self.build(
            "InsertRuledSurfaceFromEdge2", args, "Ruled Surface1", "RuledSrf", 900
        )
        feature = self.FeatureByName("Ruled Surface1")
        if feature is None:
            return None
        feature.GetDefinition = lambda: self.ruled
        feature.ModifyDefinition = lambda data, model, comp: self.modify_ruled
        return feature

    def InsertDeleteHole(self) -> Any:
        return self.build("InsertDeleteHole", (), "DeleteHole1", "DelHole", 333.78)


class _Harness(_ExtrasHarness, SolidWorksSurfaceFullMixin):
    def __init__(self, model: _Model) -> None:
        super().__init__(model)
        self.picks: list[tuple[list[float], int]] = []

    def _sf_pick(self, model: Any, kind: str, point_mm: list[float]) -> Any:
        return ("edge", tuple(point_mm))

    def _sf_select_entity(self, model: Any, entity: Any, mark: int) -> None:
        self.picks.append((list(entity[1]), mark))


@pytest.fixture(autouse=True)
def _no_pywin32(monkeypatch) -> None:
    monkeypatch.setattr(surface_extras, "_array", list)
    monkeypatch.setattr(surface_faces, "_array", list)
    monkeypatch.setattr(surface_full, "_array", list)
    monkeypatch.setattr(surface_full, "_byref", lambda kind: SimpleNamespace(value=0))
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.features._null_callout", lambda: None
    )


# ---- get_sketch_geometry ------------------------------------------------------------


@pytest.mark.asyncio
async def test_sketch_geometry_reads_every_kind() -> None:
    result = await _Harness(_Model()).get_sketch_geometry("Sketch1")
    assert result.is_success, result.error
    data = result.data
    assert data["fully_defined"] is True and data["is_3d"] is False
    # a Top-plane fake: sketch (x, y) -> part (x, 0, -y)
    assert data["plane"]["x_axis"] == [1.0, 0.0, 0.0]
    assert data["plane"]["y_axis"] == [0.0, 0.0, -1.0]
    kinds = [s["kind"] for s in data["segments"]]
    assert kinds == ["line", "line", "arc", "ellipse", "spline", "spline", "other"]
    line, cons, arc, ellipse, spline, empty, _other = data["segments"]
    assert line["construction"] is False and cons["construction"] is True
    assert line["end"]["sketch_mm"] == [10.0, 0.0]
    assert line["end"]["part_mm"] == [10.0, 0.0, 0.0]
    assert arc["radius_mm"] == 10.0 and arc["center"]["sketch_mm"] == [0.0, 0.0]
    assert ellipse["major_point"]["sketch_mm"] == [45.0, 40.0]
    assert ellipse["minor_point"]["part_mm"] == [0.0, 0.0, -60.0]
    assert [p["sketch_mm"] for p in spline["fit_points"]] == [[0, 0], [10, 5], [20, 0]]
    assert spline["start"]["sketch_mm"] == [0, 0] and "start" not in empty
    assert data["count"] == 7


@pytest.mark.asyncio
async def test_sketch_geometry_errors() -> None:
    harness = _Harness(_Model())
    assert "sketch_name" in (await harness.get_sketch_geometry("")).error
    assert "No sketch named 'Nope'" in (await harness.get_sketch_geometry("Nope")).error


# ---- create_ruled_surface -----------------------------------------------------------


@pytest.mark.asyncio
async def test_ruled_surface_selects_marks_and_sets_the_definition() -> None:
    model = _Model()
    harness = _Harness(model)
    result = await harness.create_ruled_surface(
        [[169.3, 247.5, 1.68]], "tapered_to_vector", 70, "Top Plane", 30, flip=True
    )
    assert result.is_success, result.error
    assert result.data["feature"] == "Ruled Surface1"
    assert harness.picks == [([169.3, 247.5, 1.68], 4)]
    assert ("Top Plane", 1, True) in model.selected
    # the insert takes the type 0-based
    assert _calls(model, "InsertRuledSurfaceFromEdge2")[0][0] == 2
    assert model.ruled.Type == 3
    assert model.ruled.Distance == pytest.approx(0.07)
    assert model.ruled.Angle == pytest.approx(math.radians(210))


@pytest.mark.asyncio
async def test_ruled_surface_errors() -> None:
    model = _Model()
    harness = _Harness(model)
    bad = await harness.create_ruled_surface([[0, 0, 0]], "tapered_to_vector", 70)
    assert "needs a reference_plane" in bad.error
    model.modify_ruled = False
    refused = await harness.create_ruled_surface([[0, 0, 0]], "sweep", 10)
    assert "refused the ruled surface's angle and distance" in refused.error
    empty = _Model()
    empty.builds = False
    none = await _Harness(empty).create_ruled_surface(
        [[0, 0, 0]], "normal_to_surface", 10
    )
    assert "built no ruled surface" in none.error


# ---- delete_hole --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_delete_hole_selects_each_edge() -> None:
    model = _Model()
    harness = _Harness(model)
    result = await harness.delete_hole([[128, 0.56, -32.3], [120, 0.77, -32.3]])
    assert result.is_success, result.error
    assert result.data["feature"] == "DeleteHole1"
    assert [mark for _p, mark in harness.picks] == [0, 0]
    assert _calls(model, "InsertDeleteHole") == [()]
    assert "edge_points_mm" in (await harness.delete_hole([])).error


# ---- measure_cavity_volume ----------------------------------------------------------


class _CavityBody:
    def __init__(self, model: _CavityModel) -> None:
        self.model = model

    def _volume(self) -> float:
        return self.model.full if self.model.suppressed else self.model.shelled

    def GetMassProperties(self, density: float) -> list[float]:
        return [0, 0, 0, self._volume() / 1e9]

    def Copy(self) -> Any:
        below = (
            self.model.full_below if self.model.suppressed else self.model.shelled_below
        )
        part = SimpleNamespace(GetMassProperties=lambda d: [0, 0, 0, below / 1e9])
        return SimpleNamespace(Operations2=lambda op, box, err: [part, None])


class _ShellFeature:
    def __init__(self, model: _CavityModel) -> None:
        self.model = model
        self.Name = "Shell1"

    def GetTypeName2(self) -> str:
        return "Shell"

    def GetNextFeature(self) -> Any:
        return None

    def Select2(self, append: bool, mark: int) -> bool:
        return True

    def IsSuppressed(self) -> bool:
        return self.model.suppressed


class _CavityModel:
    def __init__(self, shells: int = 1) -> None:
        self.full, self.shelled = 606600.0, 0.0
        self.full_below, self.shelled_below = 515522.0, 0.0
        self.suppressed = False
        self.stuck = False
        self.shells = shells
        self.shell = _ShellFeature(self)
        self.boxes: list[Any] = []

    def FirstFeature(self) -> Any:
        return self.shell if self.shells == 1 else None

    def FeatureByName(self, name: str) -> Any:
        return self.shell

    def GetBodies2(self, kind: int, visible: bool) -> list[Any]:
        return [_CavityBody(self)]

    def ClearSelection2(self, all_: bool) -> None:
        return None

    def ForceRebuild3(self, top: bool) -> bool:
        return True

    def EditSuppress2(self) -> bool:
        if not self.stuck:
            self.suppressed = True
        return not self.stuck

    def EditUnsuppress2(self) -> bool:
        self.suppressed = False
        return True


def _cavity_harness(model: _CavityModel) -> _Harness:
    harness = _Harness(_Model())
    harness.currentModel = model
    harness.swApp = SimpleNamespace(
        GetModeler=lambda: SimpleNamespace(
            CreateBodyFromBox3=lambda data: model.boxes.append(data) or "box"
        )
    )
    return harness


@pytest.mark.asyncio
async def test_cavity_volume_is_unshelled_minus_shelled() -> None:
    model = _CavityModel()
    result = await _cavity_harness(model).measure_cavity_volume(115.7417)
    assert result.is_success, result.error
    assert result.data["below_mm3"] == pytest.approx(515522.0)
    assert result.data["above_mm3"] == pytest.approx(91078.0)
    assert result.data["total_mm3"] == pytest.approx(606600.0)
    assert result.data["shell_feature"] == "Shell1"
    assert model.suppressed is False  # the Shell is back
    assert model.boxes[0][4] == 1.0  # the box rises along y


@pytest.mark.asyncio
async def test_cavity_volume_errors() -> None:
    assert (
        "axis"
        in (await _cavity_harness(_CavityModel()).measure_cavity_volume(1, "w")).error
    )
    none = await _cavity_harness(_CavityModel(shells=0)).measure_cavity_volume(10)
    assert "exactly one Shell feature; found 0" in none.error
    stuck = _CavityModel()
    stuck.stuck = True
    refused = await _cavity_harness(stuck).measure_cavity_volume(10)
    assert "Could not suppress 'Shell1'" in refused.error
    two = _CavityModel()
    two.GetBodies2 = lambda kind, visible: []  # type: ignore[method-assign]
    assert (
        "one solid body; found 0"
        in (await _cavity_harness(two).measure_cavity_volume(10)).error
    )


@pytest.mark.asyncio
async def test_reads_need_a_part() -> None:
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    harness = _Harness(_Model())
    harness._require_doc_type = lambda allowed, op: AdapterResult(  # type: ignore[method-assign]
        status=AdapterResultStatus.ERROR, error=f"{op} needs a part"
    )
    assert (await harness.get_sketch_geometry("Sketch1")).error == (
        "get_sketch_geometry needs a part"
    )
    assert (await harness.measure_cavity_volume(10)).error == (
        "measure_cavity_volume needs a part"
    )
