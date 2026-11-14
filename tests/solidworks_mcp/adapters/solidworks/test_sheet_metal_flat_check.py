"""Unit tests for the flat pattern check, over a fake flat body.

The fake flat lies in the y = 0 plane. Its top face's loop is a bow-tie,
(0,0) -> (10,10) -> (10,0) -> (0,10) -> (0,0) in x and z, whose first and
third edges cross; their side faces belong to two flanges.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import sheet_metal_flat_check as fc
from solidworks_mcp.adapters.solidworks.sheet_metal_flat_check import (
    SolidWorksSheetMetalFlatCheckMixin,
    crossings,
    plane_basis,
)


def test_crossings() -> None:
    bow = [((0, 0), (10, 10), ("A",)), ((10, 0), (0, 10), ("B",))]
    assert len(crossings(bow)) == 1
    touching = [((0, 0), (10, 0), ()), ((10, 0), (10, 10), ())]  # share an end
    assert crossings(touching) == []
    t_joint = [((0, 0), (10, 0), ()), ((5, 0), (5, 10), ())]  # one end on the other
    assert crossings(t_joint) == []
    apart = [((0, 0), (1, 0), ()), ((0, 5), (1, 5), ())]
    assert crossings(apart) == []


@pytest.mark.parametrize("normal", [[0.0, 1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, -1.0]])
def test_plane_basis_is_orthonormal_and_in_the_plane(normal) -> None:
    u, v = plane_basis(normal)
    for w in (u, v):
        assert math.isclose(sum(c * c for c in w), 1.0)
        assert abs(sum(a * b for a, b in zip(w, normal, strict=True))) < 1e-12
    assert abs(sum(a * b for a, b in zip(u, v, strict=True))) < 1e-12


# ---- the fake flat body ---------------------------------------------------------------


def _owner(name):
    return SimpleNamespace(
        GetFeature=lambda: None if name is None else SimpleNamespace(Name=name)
    )


class _Edge:
    def __init__(self, a, b, owners, curve=None):
        self.a = (a[0] / 1000, 0.0, a[1] / 1000)
        self.b = (b[0] / 1000, 0.0, b[1] / 1000)
        self.owners = owners
        self.curve = curve or SimpleNamespace(IsLine=lambda: True)

    def GetCurveParams3(self):
        return SimpleNamespace(StartPoint=self.a, EndPoint=self.b)

    def GetCurve(self):
        return self.curve

    def GetTwoAdjacentFaces2(self):
        return [_owner(n) for n in self.owners]


def _arc(points):
    flat = []
    for x, z in points:
        flat += [x / 1000, 0.0, z / 1000]
    return SimpleNamespace(IsLine=lambda: False, GetTessPts=lambda *a: flat)


class _Face:
    def __init__(self, area, edges, plane=True, params_callable=False):
        self.area = area
        self.edges = edges
        params = [0.0, 1.0, 0.0, 0.0, 0.0, 0.0]
        self.surface = SimpleNamespace(
            IsPlane=lambda: plane,
            PlaneParams=(lambda: params) if params_callable else params,
        )

    def GetSurface(self):
        return self.surface

    def GetArea(self):
        return self.area

    def GetLoops(self):
        return [SimpleNamespace(GetEdges=lambda: self.edges)]


def _bow_tie(params_callable=False):
    edges = [
        _Edge((0, 0), (10, 10), ["Edge-Flange1", "Flat-Pattern1"]),
        _Edge((10, 10), (10, 0), [None]),
        _Edge((10, 0), (0, 10), ["Edge-Flange2"]),
        _Edge(
            (0, 10), (0, 0), ["Flat-Pattern1"], curve=_arc([(0, 10), (-1, 5), (0, 0)])
        ),
    ]
    return _Face(100e-6, edges, params_callable=params_callable)


class _Body:
    def __init__(self, faces, box=(0.0, -0.002, -0.01, 0.01, 0.0, 0.0)):
        self.faces = faces
        self.box = box

    def GetFaces(self):
        return self.faces

    def GetBodyBox(self):
        return self.box


class _Model:
    def __init__(self, bodies):
        self.bodies = bodies

    def GetBodies2(self, kind, visible):
        return self.bodies


class _Harness(SolidWorksSheetMetalFlatCheckMixin):
    def __init__(self, model: Any = None, flat: Any = "flat") -> None:
        self.currentModel = model
        self.flat = SimpleNamespace(Name="Flat-Pattern1") if flat == "flat" else flat
        self.toggles: list[bool] = []

    def _handle_com_operation(self, name, operation, *args):
        try:
            data = operation(*args)
        except Exception as e:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    def _attempt(self, operation, default=None):
        try:
            return operation()
        except Exception:
            return default

    def _sm_require_part(self, operation):
        if self.currentModel is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        return None

    def _sm_parameters(self):
        return {}

    def _sm_first(self, type_name):
        return self.flat

    def _sm_set_flat_pattern(self, flat, suppress):
        self.toggles.append(suppress)

    def _sm_volume(self):
        return 200.0


@pytest.fixture(autouse=True)
def _folded(monkeypatch) -> None:
    monkeypatch.setattr(fc, "_is_suppressed", lambda adapter, feature: True)


@pytest.mark.asyncio
async def test_an_overlapping_flat_names_its_features() -> None:
    small = _Face(1e-6, [])
    curved = _Face(500e-6, [], plane=False)
    model = _Model(
        [
            _Body(
                [
                    small,
                    _bow_tie(),
                    curved,
                    SimpleNamespace(GetSurface=lambda: None, GetArea=lambda: 1),
                ]
            )
        ]
    )
    harness = _Harness(model)

    result = await harness.check_flat_pattern()

    data = result.data
    assert data["overlaps"] is True
    assert data["crossings"] == 1
    assert data["overlapping_features"] == ["Edge-Flange1", "Edge-Flange2"]
    assert data["flat_extents_mm"] == pytest.approx([10, 2, 10])
    assert data["was_flat"] is False
    assert harness.toggles == [False, True]  # flattened, then folded


@pytest.mark.asyncio
async def test_a_flat_that_was_flat_ends_folded(monkeypatch) -> None:
    monkeypatch.setattr(fc, "_is_suppressed", lambda adapter, feature: False)
    square = _Face(
        100e-6,
        [
            _Edge((0, 0), (10, 0), ["Base-Flange1"]),
            _Edge((10, 0), (10, 10), ["Base-Flange1"]),
            _Edge((10, 10), (0, 10), ["Base-Flange1"], curve=_arc([])),
            _Edge((0, 10), (0, 0), ["Base-Flange1"]),
        ],
        params_callable=True,
    )
    harness = _Harness(_Model([_Body([square], box=(0, 0, 0)), _Body([square])]))

    result = await harness.check_flat_pattern()

    assert result.data["overlaps"] is False
    assert result.data["overlapping_features"] == []
    assert result.data["was_flat"] is True
    assert harness.toggles == [True]


@pytest.mark.asyncio
async def test_flat_check_failures_still_fold_back() -> None:
    no_face = _Harness(_Model([_Body([_Face(1.0, [], plane=False)])]))
    result = await no_face.check_flat_pattern()
    assert "has no flat face to check" in result.error
    assert no_face.toggles == [False, True]

    no_body = _Harness(_Model([]))
    assert "The flat pattern has no body" in (await no_body.check_flat_pattern()).error


@pytest.mark.asyncio
async def test_check_flat_pattern_guards() -> None:
    assert (await _Harness().check_flat_pattern()).error == "No active model"
    missing = await _Harness(_Model([]), flat=None).check_flat_pattern()
    assert "has no Flat-Pattern feature to check" in missing.error
