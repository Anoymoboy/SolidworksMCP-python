"""Unit tests for the surfacing faces mixin (phase 3) against fake COM objects."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import surface_faces
from solidworks_mcp.adapters.solidworks.surface_faces import (
    SolidWorksSurfaceFacesMixin,
    check_fillet,
    check_move,
)

from .test_surface_edits import _EditManager, _EditModel, _Sheet
from .test_surfacing import _Body, _calls, _Edge, _Face

# ---- pure helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (("spin", 1, None, None, None), "move_type must be one of"),
        (("offset", 0, None, None, None), "An offset needs distance_mm"),
        (("offset", None, None, None, None), "An offset needs distance_mm"),
        (("translate", None, [0, 0, 0], None, None), "A translate needs translate_mm"),
        (("translate", None, [1, 2], None, None), "A translate needs translate_mm"),
        (("rotate", None, None, [0, 0], [0, 0, 5]), "A rotate needs origin_mm"),
        (("rotate", None, None, [0, 0, 0], [0, 0, 0]), "A rotate needs angles_deg"),
    ],
)
def test_move_inputs(args, problem) -> None:
    assert problem in check_move(*args)


def test_good_moves() -> None:
    assert check_move("offset", -5, None, None, None) is None
    assert check_move("translate", None, [5, 0, 0], None, None) is None
    assert check_move("rotate", None, None, [0, 0, 0], [0, 0, 10]) is None


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ((0, [[0, 0, 0]], None, None, None), "radius_mm"),
        ((5, None, None, None, None), "not both"),
        ((5, [[0, 0, 0]], [[0, 0, 0]], None, None), "not both"),
        ((5, [[0, 0, 0]], None, None, [0, 0, 0]), "for a face fillet only"),
        ((5, [[0, 0]], None, None, None), "edge_points_mm"),
        ((5, None, [[0, 0, 0]], [], None), "face2_points_mm"),
        ((5, None, [[0, 0, 0]], [[1, 1, 1]], [0, 0]), "side_point_mm"),
    ],
)
def test_fillet_inputs(args, problem) -> None:
    assert problem in check_fillet(*args)


@pytest.mark.parametrize(
    ("profile", "rho", "problem"),
    [
        ("round", None, "profile must be one of"),
        ("conic_rho", None, "needs rho between 0 and 1"),
        ("conic_rho", 1.0, "needs rho between 0 and 1"),
        ("circular", 0.5, "rho is for profile conic_rho only"),
    ],
)
def test_fillet_profiles(profile, rho, problem) -> None:
    assert problem in check_fillet(5, [[0, 0, 0]], None, None, None, profile, rho)
    assert check_fillet(5, [[0, 0, 0]], None, None, None, "conic_rho", 0.5) is None


def test_good_fillets() -> None:
    assert check_fillet(5, [[0, 0, 0]], None, None, None) is None
    assert check_fillet(5, None, [[0, 0, 0]], [[1, 1, 1]], [2, 2, 2]) is None


# ---- fake COM ---------------------------------------------------------------------------


class _Data:
    """ISimpleFilletFeatureData2: faces, radius, and the indexed reverse flags."""

    def __init__(self, model: _FaceModel) -> None:
        self.model = model
        self.faces: dict[int, Any] = {}
        self.reverse = {1: False, 2: False}
        self._oleobj_ = SimpleNamespace(InvokeTypes=self._invoke)

    def Initialize(self, kind: int) -> None:
        self.kind = kind

    def SetFaces(self, which: int, faces: Any) -> None:
        self.faces[which] = list(getattr(faces, "value", faces))

    def AccessSelections(self, model: Any, component: Any) -> bool:
        return True

    def _invoke(self, dispid, lcid, flags, ret, args, which, value) -> None:  # noqa: ANN001
        assert (dispid, flags) == (53, 4)
        self.reverse[which] = value


class _FaceManager(_EditManager):
    def InsertMoveFace3(self, *args) -> Any:
        return self.model.build("InsertMoveFace3", args, "Move Face1", "MoveFace")

    def FeatureFillet3(self, *args) -> Any:
        return self.model.build("FeatureFillet3", args, "Fillet1", "Fillet", 2035.6)

    def CreateDefinition(self, kind: int) -> Any:
        self.model.data = _Data(self.model)
        return self.model.data

    def CreateFeature(self, data: Any) -> Any:
        self.model.build("CreateFeature", (data.kind,), "Fillet1", "Fillet", 1514.16)
        if not self.model.builds:
            return None
        feature = self.model.tree[-1]
        feature.GetDefinition = lambda: data
        feature.ModifyDefinition = self.model.modify_fillet
        return feature

    def InsertCutSurface(self, *args) -> Any:
        return self.model.build("InsertCutSurface", args, "SurfaceCut1", "SurfCut")


class _FaceModel(_EditModel):
    #: Distance (mm) from the side point to the fillet face for each pair.
    SIDE_GAPS = {(True, True): 9.0, (True, False): 0.5, (False, True): None}

    def __init__(self) -> None:
        super().__init__()
        self.FeatureManager = _FaceManager(self)
        self.modifies: list[tuple[bool, bool]] = []

    def InsertDeleteFace2(self, *args) -> Any:
        return self.build("InsertDeleteFace2", args, "DeleteFace1", "DelFace", 4000)

    def modify_fillet(self, data: Any, model: Any, component: Any) -> bool:
        pair = (data.reverse[1], data.reverse[2])
        self.modifies.append(pair)
        gap = self.SIDE_GAPS.get(pair)
        self.fillet_face.near = (
            None
            if gap is None
            else [v + (gap if i == 0 else 0) for i, v in enumerate(self.side)]
        )
        return gap is not None


class _Curved(_Face):
    """A non-planar face (the fillet's round)."""

    def GetSurface(self) -> Any:
        return SimpleNamespace(IsPlane=lambda: False)


class _Flat(_Face):
    def GetSurface(self) -> Any:
        return SimpleNamespace(IsPlane=lambda: True)


class _Harness(SolidWorksSurfaceFacesMixin):
    def __init__(self, model: _FaceModel) -> None:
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
        return None


@pytest.fixture(autouse=True)
def _no_pywin32(monkeypatch) -> None:
    """Plain lists instead of VARIANTs, so the fakes run on any OS."""
    monkeypatch.setattr(surface_faces, "_array", list)
    monkeypatch.setattr(surface_faces, "_faces_array", list)
    monkeypatch.setattr(surface_faces, "_out_long", lambda: SimpleNamespace(value=0))
    monkeypatch.setattr(surface_faces, "_null_callout", lambda: None)


def _block() -> _FaceModel:
    model = _FaceModel()
    model.solids.append(
        _Body("Boss-Extrude1", [_Face(1200, near=[20, 20, -15])], [], volume_mm3=24000)
    )
    return model


# ---- move, delete ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_move_face_offset_translate_rotate() -> None:
    model = _block()
    result = await _Harness(model).move_face([[20, 20, -15]], "offset", -5)
    assert result.data["feature"] == "Move Face1"
    assert model.solids[0].faces[0].selected == 1
    assert _calls(model, "InsertMoveFace3") == [
        (0, True, 0.0, 0.005, None, None, 0, 0.0)
    ]

    model = _block()
    await _Harness(model).move_face(
        [[20, 20, -15]], "translate", translate_mm=[5, 0, 0]
    )
    (args,) = _calls(model, "InsertMoveFace3")
    assert args[0] == 1 and args[4] == [0.005, 0.0, 0.0]

    model = _block()
    model.builds = False
    result = await _Harness(model).move_face(
        [[20, 20, -15]], "rotate", origin_mm=[40, 0, 0], angles_deg=[0, 0, 10]
    )
    (args,) = _calls(model, "InsertMoveFace3")
    assert args[0] == 2
    assert args[5] == pytest.approx([0.04, 0, 0, 0, 0, math.radians(10)])
    assert "turned [0, 0, 10]° about [40, 0, 0] mm" in result.error

    assert "move_type" in (await _Harness(model).move_face([[0, 0, 0]], "x")).error


@pytest.mark.asyncio
async def test_delete_face_modes() -> None:
    model = _block()
    result = await _Harness(model).delete_face([[20, 20, -15]], "delete_and_patch")
    assert result.data["feature"] == "DeleteFace1"
    assert _calls(model, "InsertDeleteFace2") == [(1,)]
    assert model.solids[0].faces[0].selected == 0
    assert (
        "mode must be one of"
        in (await _Harness(model).delete_face([[0, 0, 0]], "erase")).error
    )


# ---- fillets ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_edge_fillet_on_a_surface() -> None:
    model = _FaceModel()
    edge = _Edge(2, near=[40, 0, 15])
    model.sheets.append(_Sheet(model, "Surface-Extrude1", [], [edge]))
    result = await _Harness(model).add_surface_fillet(5, edge_points_mm=[[40, 0, 15]])

    assert result.data["feature"] == "Fillet1"
    assert edge.selected == 1
    (args,) = _calls(model, "FeatureFillet3")
    assert args[:5] == (195, 0.005, 0.0, 0.0, 0)


def _two_surfaces(side: list[float] | None = None) -> _FaceModel:
    model = _FaceModel()
    plane = _Flat(1600, near=[10, 0, 10])
    wall = _Flat(1200, near=[30, 15, 10])
    model.sheet("Surface-Plane1", plane)
    model.sheet("Surface-Extrude1", wall)
    model.side = side or [0, 0, 0]
    model.fillet_face = _Curved(157, near=None)
    model.sheet("Round", model.fillet_face)
    return model


@pytest.mark.asyncio
async def test_face_fillet_default_side() -> None:
    model = _two_surfaces()
    result = await _Harness(model).add_surface_fillet(
        5, face1_points_mm=[[10, 0, 10]], face2_points_mm=[[30, 15, 10]]
    )
    assert result.is_success, result.error
    data = model.data
    assert data.kind == 2
    assert [len(data.faces[1]), len(data.faces[2])] == [1, 1]
    assert data.DefaultRadius == 0.005 and data.TrimAndAttachSurfaces is True
    assert model.modifies == []


@pytest.mark.asyncio
async def test_face_fillet_side_point_keeps_the_nearest_pair() -> None:
    model = _two_surfaces(side=[25, 3, 0])
    result = await _Harness(model).add_surface_fillet(
        5,
        face1_points_mm=[[10, 0, 10]],
        face2_points_mm=[[30, 15, 10]],
        side_point_mm=[25, 3, 0],
    )
    assert result.is_success, result.error
    # Every pair tried, then the nearest (True, False: 0.5 mm) set again.
    assert model.modifies == [
        (True, True),
        (True, False),
        (False, True),
        (False, False),
        (True, False),
    ]


@pytest.mark.asyncio
async def test_face_fillet_with_no_side_that_builds() -> None:
    model = _two_surfaces(side=[25, 3, 0])
    model.SIDE_GAPS = {}
    result = await _Harness(model).add_surface_fillet(
        5,
        face1_points_mm=[[10, 0, 10]],
        face2_points_mm=[[30, 15, 10]],
        side_point_mm=[25, 3, 0],
    )
    assert "No side of the face fillet builds" in result.error


@pytest.mark.asyncio
async def test_face_fillet_that_builds_nothing() -> None:
    model = _two_surfaces()
    model.builds = False
    result = await _Harness(model).add_surface_fillet(
        5,
        face1_points_mm=[[10, 0, 10]],
        face2_points_mm=[[30, 15, 10]],
        side_point_mm=[25, 3, 0],
    )
    assert "built no fillet from faces at" in result.error
    assert "radius_mm" in (await _Harness(model).add_surface_fillet(0)).error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("profile", "rho", "expect"),
    [
        ("curvature_continuous", None, {"CurvatureContinuous": True}),
        (
            "conic_rho",
            0.4,
            {"ConicTypeForCrossSectionProfile": 1, "DefaultConicRhoOrRadius": 0.4},
        ),
    ],
)
async def test_edge_fillet_with_a_profile_uses_the_definition(
    profile, rho, expect
) -> None:
    model = _FaceModel()
    edge = _Edge(2, near=[40, 0, 15])
    model.sheets.append(_Sheet(model, "Surface-Knit1", [], [edge]))
    result = await _Harness(model).add_surface_fillet(
        3, edge_points_mm=[[40, 0, 15]], profile=profile, rho=rho
    )
    assert result.is_success, result.error
    data = model.data
    assert data.kind == 0 and data.Edges == [edge]
    assert data.DefaultRadius == 0.003 and data.TrimAndAttachSurfaces is True
    for name, value in expect.items():
        assert getattr(data, name) == value
    assert _calls(model, "FeatureFillet3") == []

    model.builds = False
    failed = await _Harness(model).add_surface_fillet(
        3, edge_points_mm=[[40, 0, 15]], profile=profile, rho=rho
    )
    assert f"(r 3 mm, {profile})" in failed.error


class _Owned(_Flat):
    def __init__(self, area: float, near: list[float], body: Any) -> None:
        super().__init__(area, near)
        self.body = body

    def GetBody(self) -> Any:
        return self.body


@pytest.mark.asyncio
async def test_face_fillet_on_separate_bodies_suggests_knitting(monkeypatch) -> None:
    from solidworks_mcp.adapters.solidworks import face_selection

    monkeypatch.setattr(face_selection, "same_com_object", lambda a, b: a is b)
    top, side = object(), object()
    model = _FaceModel()
    model.sheet("Top", _Owned(1600, [10, 0, 10], top))
    model.sheet("Side", _Owned(1200, [30, 15, 10], side))
    model.builds = False
    harness = _Harness(model)
    result = await harness.add_surface_fillet(
        3,
        face1_points_mm=[[10, 0, 10]],
        face2_points_mm=[[30, 15, 10]],
        profile="curvature_continuous",
    )
    assert "different bodies: knit them" in result.error
    assert model.data.CurvatureContinuous is True

    model.sheets[1].faces[0].body = top  # one body: no hint
    result = await harness.add_surface_fillet(
        3, face1_points_mm=[[10, 0, 10]], face2_points_mm=[[30, 15, 10]]
    )
    assert "different bodies" not in result.error


# ---- cut ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cut_with_surface() -> None:
    model = _block()
    model.sheet("Surface-Extrude1")
    result = await _Harness(model).cut_with_surface("Surface-Extrude1", flip=True)

    assert result.data["feature"] == "SurfaceCut1"
    assert model.picked == [("Surface-Extrude1", 0)]
    (args,) = _calls(model, "InsertCutSurface")
    assert args[:4] == (True, 0, True, False)
    assert [b.Name for b in args[4]] == ["Boss-Extrude1"]


@pytest.mark.asyncio
async def test_cut_errors() -> None:
    assert "surface_name" in (await _Harness(_block()).cut_with_surface(" ")).error
    no_solid = await _Harness(_FaceModel()).cut_with_surface("Right Plane")
    assert "no solid body to cut" in no_solid.error
    model = _block()
    model.builds = False
    failed = await _Harness(model).cut_with_surface("Right Plane")
    assert "SOLIDWORKS error 0; it must cross the solid" in failed.error


def test_the_variant_helpers(monkeypatch) -> None:
    monkeypatch.undo()  # the real helpers, not the autouse stand-ins
    pythoncom = pytest.importorskip("pythoncom")
    assert surface_faces._array([1.0]).varianttype == (
        pythoncom.VT_ARRAY | pythoncom.VT_R8
    )
    assert surface_faces._faces_array([]).varianttype == (
        pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH
    )
    assert surface_faces._out_long().varianttype == (
        pythoncom.VT_BYREF | pythoncom.VT_I4
    )
