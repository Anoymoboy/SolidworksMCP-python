"""Casting rays at the active part (``SolidWorksRayCastingMixin``).

The fakes follow the 2026-12-07 probe (com-api-pitfalls #106): nine numbers
per hit, 16/32 for entering/leaving, every hit along a ray returned.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import ray_casting as rc

_REAL_VARIANTS = rc._variants
_BOX = ([0.0, 0.0, 0.0], [40.0, 30.0, 20.0])
_DOWN = {"origin_mm": [20, 15, 100], "direction": [0, 0, -1]}

# ---- pure helpers ------------------------------------------------------------------


def test_ray_request() -> None:
    assert rc.ray_request([{"origin_mm": (1, 2, 3), "direction": [0, 3, 4]}]) == [
        {"origin_mm": [1.0, 2.0, 3.0], "direction": [0.0, 0.6, 0.8]}
    ]


@pytest.mark.parametrize(
    ("rays", "message"),
    [
        ([], "rays needs at least one ray."),
        (None, "rays needs at least one ray."),
        ([_DOWN] * 101, "rays takes at most 100 rays."),
        (["x"], "ray 1 needs origin_mm and direction."),
        ([{"origin_mm": [1, 2], "direction": [0, 0, 1]}], "ray 1 origin_mm must be"),
        ([{"origin_mm": [1, 2, "a"], "direction": [0, 0, 1]}], "origin_mm must be"),
        ([_DOWN, {"origin_mm": [0, 0, 0]}], "ray 2 direction must be three numbers."),
        (
            [{"origin_mm": [0, 0, 0], "direction": [0, 0, float("nan")]}],
            "direction must be three numbers",
        ),
        ([{"origin_mm": [0, 0, 0], "direction": [0, 0, 0]}], "must not be zero"),
    ],
)
def test_ray_request_refuses(rays: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message.replace("(", r"\(")):
        rc.ray_request(rays)


def test_box_hits_and_reading() -> None:
    rays = rc.ray_request(
        [
            _DOWN,
            {"origin_mm": [20, 15, 10], "direction": [0, 1, 0]},
            {"origin_mm": [100, 100, 100], "direction": [1, 0, 0]},
            {"origin_mm": [-10, 15, 10], "direction": [1, 0, 0]},
            {"origin_mm": [-10, 100, 10], "direction": [1, 0, 0]},
        ]
    )
    raw, areas = rc.box_hits(rays, *_BOX)

    down, inside, miss, along, beside = rc.hits_by_ray(raw, rays, areas, ["Boss"])

    assert [h["point_mm"] for h in down["hits"]] == [
        [20.0, 15.0, 20.0],
        [20.0, 15.0, 0.0],
    ]
    assert down["hits"][0] == {
        "point_mm": [20.0, 15.0, 20.0],
        "distance_mm": 80.0,
        "entering": True,
        "leaving": False,
        "entity": "face",
        "normal": [0.0, 0.0, 1.0],
        "face_area_mm2": 1200.0,
        "body": "Boss",
    }
    assert down["material_mm"] == 20.0 and not down["starts_inside"]
    assert inside["starts_inside"] and inside["material_mm"] == 15.0
    assert miss == {
        "origin_mm": [100.0, 100.0, 100.0],
        "direction": [1.0, 0.0, 0.0],
        "hits": [],
        "starts_inside": False,
        "material_mm": 0.0,
    }
    assert [h["distance_mm"] for h in along["hits"]] == [10.0, 50.0]
    assert along["material_mm"] == 40.0
    assert beside["hits"] == []


def test_reading_odd_rows() -> None:
    rays = rc.ray_request([_DOWN])
    raw = [
        [5, 0, 2, 0.02, 0.015, 0.02, 0, 0, 1],  # an edge, unknown body
        [0, 7, 1, 0, 0, 0, 0, 0, 1],  # a ray that was not cast
        [0, 0, 8, 0.02, 0.015, 0.01, 0, 0, 1],  # no entity bit
        [0, 0, 4, 0.02, 0.015, 0.0, 0, 0, 1],  # a vertex
    ]

    (ray,) = rc.hits_by_ray([v for row in raw for v in row], rays, [None], ["Boss"])

    assert [(h["entity"], h["body"], h["face_area_mm2"]) for h in ray["hits"]] == [
        ("edge", None, None),
        ("unknown", "Boss", None),
        ("vertex", "Boss", None),
    ]
    assert ray["material_mm"] == 0.0
    assert rc.hits_by_ray(None, rays, [], [])[0]["hits"] == []


def test_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    pythoncom = types.SimpleNamespace(VT_ARRAY=0x2000, VT_R8=5, VT_DISPATCH=9)
    client = types.SimpleNamespace(VARIANT=lambda kind, value: (kind, value))
    monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)

    bodies, points, vectors = _REAL_VARIANTS(["b"], rc.ray_request([_DOWN]))

    assert bodies == (0x2009, ["b"])
    assert points == (0x2005, [0.02, 0.015, 0.1])
    assert vectors == (0x2005, [0.0, 0.0, -1.0])


# ---- fake COM ----------------------------------------------------------------------


class _Face:
    def __init__(self, area: float, broken: bool = False) -> None:
        self.area, self.broken = area, broken

    def GetArea(self) -> float:  # noqa: N802
        if self.broken:
            raise RuntimeError("no area")
        return self.area


class _Body:
    Name = "Boss-Extrude1"


class _Ext:
    def __init__(self, model: _Model) -> None:
        self.model = model

    def RayIntersections(
        self, bodies, rays, _vectors, options, radius, offset, precise
    ):  # noqa: N802
        assert (options, radius, offset, precise) == (7, 0.0, 0.0, True)
        raw, areas = rc.box_hits(rays, *_BOX)
        self.model.raw = raw
        self.model.faces = [_Face(a) for a in areas]
        if self.model.faces and self.model.broken_face:
            self.model.faces[0] = _Face(0.0, broken=True)
            self.model.faces.append(None)
        return len(areas)


class _Model:
    def __init__(self, bodies: list[Any] | None = None) -> None:
        self.bodies = [_Body()] if bodies is None else bodies
        self.raw: list[float] = []
        self.faces: list[Any] = []
        self.broken_face = False
        self.Extension = _Ext(self)

    def GetBodies2(self, kind: int, visible: bool) -> list[Any]:  # noqa: N802
        assert (kind, visible) == (0, True)
        return self.bodies

    def GetRayIntersectionsPoints(self) -> list[float]:  # noqa: N802
        return self.raw

    def GetRayIntersectionsTopology(self) -> list[Any]:  # noqa: N802
        return self.faces


class _Mixin(rc.SolidWorksRayCastingMixin):
    def __init__(self, model: Any) -> None:
        self.currentModel = model

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture(autouse=True)
def _fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    monkeypatch.setattr(rc, "_variants", lambda bodies, rays: (bodies, rays, None))


@pytest.mark.asyncio
async def test_casts_and_reads_back() -> None:
    model = _Model()
    model.broken_face = True

    result = await _Mixin(model).cast_rays(
        [_DOWN, {"origin_mm": [100, 100, 100], "direction": [1, 0, 0]}]
    )

    assert result.is_success, result.error
    down, miss = result.data["rays"]
    assert result.data["hit_count"] == 2
    assert [h["face_area_mm2"] for h in down["hits"]] == [1200.0, None]
    assert down["hits"][1]["body"] == "Boss-Extrude1"
    assert down["material_mm"] == 20.0 and miss["hits"] == []


@pytest.mark.asyncio
async def test_no_hits_reads_nothing() -> None:
    result = await _Mixin(_Model()).cast_rays(
        [{"origin_mm": [100, 100, 100], "direction": [1, 0, 0]}]
    )

    assert result.data["hit_count"] == 0


@pytest.mark.asyncio
async def test_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = await _Mixin(_Model()).cast_rays([])
    no_model = await _Mixin(None).cast_rays([_DOWN])
    no_body = await _Mixin(_Model(bodies=[])).cast_rays([_DOWN])
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    assembly = await _Mixin(_Model()).cast_rays([_DOWN])

    assert bad.error == "rays needs at least one ray."
    assert no_model.error == "No active model"
    assert no_body.error == "The part has no solid body to cast rays at."
    assert assembly.error.startswith("cast_rays needs an active part document")
