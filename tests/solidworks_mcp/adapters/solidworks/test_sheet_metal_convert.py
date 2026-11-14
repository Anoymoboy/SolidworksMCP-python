"""Unit tests for Convert to Sheet Metal, over a fake solid part.

The fake part comes from ``test_sheet_metal`` (not sheet metal yet). Here it
also has a solid body, faces and edges by rounded mm point, and
``InsertConvertToSheetMetal2``, which returns False as SOLIDWORKS does and adds
the Sheet-Metal and Convert-Solid features (with a bend per edge) only when the
fixed face is on mark 0 and every bend edge, on mark 1, lies on that face.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks import sheet_metal_convert as smc
from solidworks_mcp.adapters.solidworks import sheet_metal_folds as smf
from solidworks_mcp.adapters.solidworks.sheet_metal_convert import (
    SolidWorksSheetMetalConvertMixin,
    check_convert_inputs,
)

from .test_sheet_metal import _Feature, _Harness, _Manager, _Model, _with_subs
from .test_sheet_metal_folds import _Face

_FACE = [0, 40, 0]
_EDGES = [[0, 40, 30], [0, 40, -30], [50, 40, 0], [-50, 40, 0]]


class _Edge:
    def __init__(self, on_face: bool = True) -> None:
        self.on_face = on_face


class _ConvertManager(_Manager):
    def InsertConvertToSheetMetal2(self, *args):
        model = self.model
        self.calls.append(("InsertConvertToSheetMetal2", args))
        picks = model.selection_log[model.cleared_at :]
        faces = [e for e, mark in picks if isinstance(e, _Face) and mark == 0]
        edges = [e for e, mark in picks if isinstance(e, _Edge) and mark == 1]
        if model.partial:
            model.features.insert(-1, _Feature(model, "Stray1", "Stray"))
        if model.builds and faces and edges and all(e.on_face for e in edges):
            convert = _Feature(model, "Convert-Solid1", "SolidToSheetMetal")
            _with_subs(convert, *["OneBend"] * len(edges))
            model.features[-1:-1] = [
                _Feature(model, "Sheet-Metal1", "SheetMetal", model.sm_data),
                convert,
            ]
            model.volume = 2.6e-5
            if model.loses_body:
                model.box = None
        return False  # as SOLIDWORKS, even when it builds


class _SolidModel(_Model):
    def __init__(self) -> None:
        super().__init__()
        self.FeatureManager = _ConvertManager(self)
        self.features.append(_Feature(self, "Boss-Extrude1", "Extrusion"))
        self.features.append(_Feature(self, "End", "Marker"))
        self.faces: dict[tuple, Any] = {
            (0, 40, 0): _Face("plane"),
            (50, 20, 0): _Face("plane"),
        }
        self.faces[(0, 0, 9)] = _Face("cylinder")
        self.edges = {tuple(p): _Edge() for p in _EDGES}
        self.edges[(0, 0, 30)] = _Edge(on_face=False)
        self.box: Any = (-0.05, 0.0, -0.03, 0.05, 0.04, 0.03)
        self.volume = 2.71335e-5
        self.partial = False
        self.loses_body = False
        self.unselectable: set[int] = set()

    def GetBodies2(self, _kind, _visible):
        if self.box is None:
            return ()
        return (SimpleNamespace(GetBodyBox=lambda: self.box),)


class _Picker:
    def __init__(self, adapter) -> None:
        self.model = adapter.currentModel

    def nearest(self, getter, point):
        table = self.model.faces if getter == "GetFaces" else self.model.edges
        entity = table.get(tuple(round(v * 1000) for v in point))
        return None if entity is None else (entity, 0.0)

    def select(self, entity, append, mark=0):
        self.model.selection_log.append((entity, mark))
        return id(entity) not in self.model.unselectable


class _ConvertHarness(SolidWorksSheetMetalConvertMixin, _Harness):
    """The convert mixin plus the fake adapter members."""


@pytest.fixture(autouse=True)
def _fakes(monkeypatch) -> None:
    for module in (smc, smf, sm):
        monkeypatch.setattr(module, "_BodyEntityPicker", _Picker)
    monkeypatch.setattr(sm, "_null_callout", lambda: None)


async def _convert(model: Any, **kwargs: Any):
    args = {
        "fixed_face_point_mm": _FACE,
        "thickness_mm": 1.5,
        "bend_radius_mm": 1.5,
        "bend_edge_points_mm": _EDGES,
        **kwargs,
    }
    return await _ConvertHarness(model).convert_to_sheet_metal(**args)


# ---- inputs -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "problem"),
    [
        ({"fixed_face_point_mm": [0, 0]}, "fixed_face_point_mm must be"),
        ({"thickness_mm": 0}, "thickness_mm must be more than 0"),
        ({"bend_radius_mm": -1}, "bend_radius_mm must be more than 0"),
        ({"bend_edge_points_mm": []}, "bend_edge_points_mm needs"),
        ({"bend_edge_points_mm": [[0, 0]]}, "bend_edge_points_mm needs"),
        ({"rip_gap_mm": -0.1}, "rip_gap_mm must be 0 or more"),
        ({"corner_type": "mitre"}, "corner_type must be one of open_butt"),
        ({"overlap_ratio": 0.5}, "applies to overlap and underlap corners only"),
        ({"corner_type": "overlap", "overlap_ratio": 1.5}, "at most 1"),
    ],
)
def test_convert_inputs_are_checked(kwargs, problem) -> None:
    args = {
        "fixed_face_point_mm": _FACE,
        "thickness_mm": 1.5,
        "bend_radius_mm": 1.5,
        "bend_edge_points_mm": _EDGES,
        **kwargs,
    }
    assert problem in check_convert_inputs(**args)


def test_good_convert_inputs_pass() -> None:
    assert check_convert_inputs(_FACE, 1.5, 1.5, _EDGES) is None
    assert check_convert_inputs(_FACE, 1.5, 1.5, _EDGES, 0, "underlap", 1.0) is None


# ---- convert_to_sheet_metal ---------------------------------------------------------


@pytest.mark.asyncio
async def test_convert_succeeds_though_solidworks_returns_false() -> None:
    model = _SolidModel()
    result = await _convert(model, corner_type="underlap", rip_gap_mm=0.5)
    assert result.is_success, result.error
    data = result.data
    assert data["features"] == ["Sheet-Metal1", "Convert-Solid1"]
    assert data["bends"] == ["OneBend"] * 4 and data["bend_count"] == 4
    assert data["thickness_mm"] == 2.0 and data["bend_radius_mm"] == 2.0  # fake data
    assert data["corner_type"] == "underlap"
    assert data["body_box_mm"] == [-50.0, 0.0, -30.0, 50.0, 40.0, 30.0]
    assert (data["volume_before_mm3"], data["volume_after_mm3"]) == (27133.5, 26000.0)
    name, args = model.FeatureManager.calls[-1]
    assert name == "InsertConvertToSheetMetal2"
    assert args == (0.0015, False, False, 0.0015, 0.0005, 1, 0.5, 2, 0.5, False)
    picks = model.selection_log[-5:]
    assert [(type(e).__name__, m) for e, m in picks] == [("_Face", 0)] + [
        ("_Edge", 1)
    ] * 4


@pytest.mark.asyncio
async def test_convert_passes_reverse_and_the_overlap_ratio() -> None:
    model = _SolidModel()
    result = await _convert(
        model, reverse_thickness=True, corner_type="overlap", overlap_ratio=0.8
    )
    assert result.is_success, result.error
    args = model.FeatureManager.calls[-1][1]
    assert args[1] is True and args[7:9] == (1, 0.8)


@pytest.mark.asyncio
async def test_edges_off_the_fixed_face_build_nothing_and_are_cleaned_up() -> None:
    model = _SolidModel()
    model.partial = True
    result = await _convert(model, bend_edge_points_mm=[[0, 0, 30]])
    assert "built no sheet metal from the selection" in result.error
    assert "Stray1" not in [f.Name for f in model.features]


@pytest.mark.asyncio
async def test_a_convert_that_loses_the_body_is_an_error() -> None:
    model = _SolidModel()
    model.loses_body = True
    assert "built no sheet metal" in (await _convert(model)).error


@pytest.mark.asyncio
async def test_convert_refusals() -> None:
    sheet = _Model(sheet_metal=True)
    assert "already sheet metal" in (await _convert(sheet)).error
    empty = _SolidModel()
    empty.box = None
    assert "no solid body to convert" in (await _convert(empty)).error
    assert (
        "No face passes through"
        in (await _convert(_SolidModel(), fixed_face_point_mm=[1, 1, 1])).error
    )
    assert (
        "the fixed face must be flat"
        in (await _convert(_SolidModel(), fixed_face_point_mm=[0, 0, 9])).error
    )
    assert (
        "give a point on an edge of the fixed face"
        in (await _convert(_SolidModel(), bend_edge_points_mm=[[9, 9, 9]])).error
    )
    assert (
        "thickness_mm must be" in (await _convert(_SolidModel(), thickness_mm=0)).error
    )
    assert "needs an active part" in (await _convert(_Model(doc_type=2))).error


@pytest.mark.asyncio
async def test_unselectable_faces_and_edges_are_reported() -> None:
    model = _SolidModel()
    model.unselectable.add(id(model.faces[(0, 40, 0)]))
    assert "Could not select the fixed face" in (await _convert(model)).error
    model = _SolidModel()
    model.unselectable.add(id(model.edges[(50, 40, 0)]))
    assert (
        "Could not select the edge at [50, 40, 0] mm" in (await _convert(model)).error
    )
