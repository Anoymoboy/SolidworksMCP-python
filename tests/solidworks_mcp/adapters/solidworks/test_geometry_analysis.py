"""Draft and wall-thickness analysis (``SolidWorksGeometryAnalysisMixin``).

The fakes follow the 2026-12-07 probe (com-api-pitfalls #108): three outward
normal components per tessellation vertex, in vertex order.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import face_selection, io
from solidworks_mcp.adapters.solidworks import geometry_analysis as ga

_UP = [0.0, 1.0, 0.0]

# ---- request -----------------------------------------------------------------------


def test_analysis_request() -> None:
    assert ga.analysis_request(" Draft ", [0, 2, 0], 2, None, "10") == {
        "analysis_type": "draft",
        "limit": 10,
        "pull_direction": [0.0, 1.0, 0.0],
        "min_draft_deg": 2.0,
    }
    assert ga.analysis_request("thickness") == {
        "analysis_type": "thickness",
        "limit": 200,
    }
    assert (
        ga.analysis_request("thickness", min_thickness_mm=1.5)["min_thickness_mm"]
        == 1.5
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("curvature",), "analysis_type must be one of draft, thickness"),
        ((None,), "analysis_type must be one of"),
        (("draft", _UP, 1.0, None, 0), "limit must be between 1 and 500."),
        (("draft", _UP, 1.0, None, "x"), "limit must be between 1 and 500."),
        (("draft", _UP, 1.0, None, 501), "limit must be between 1 and 500."),
        (("draft",), "A draft analysis needs pull_direction"),
        (("draft", [0, 1]), "pull_direction must be three numbers."),
        (("draft", [0, "a", 1]), "pull_direction must be three numbers."),
        (("draft", [0, math.inf, 1]), "pull_direction must be three numbers."),
        (("draft", [0, 0, 0]), "pull_direction must not be zero."),
        (("draft", _UP, 0), "min_draft_deg must be between 0 and 90 degrees."),
        (("draft", _UP, 90), "min_draft_deg must be between 0 and 90 degrees."),
        (("thickness", None, 1.0, 0), "min_thickness_mm must be greater than 0."),
    ],
)
def test_analysis_request_refuses(args: tuple[Any, ...], message: str) -> None:
    with pytest.raises(ValueError, match=message.replace("(", r"\(")):
        ga.analysis_request(*args)


# ---- sampling ----------------------------------------------------------------------


def _square(z_m: float, normal: list[float]) -> tuple[list[float], list[float]]:
    """Two triangles of a 10 x 10 mm square at height z (metres) and its normals."""
    big = [0, 0, z_m, 0.01, 0, z_m, 0, 0.01, z_m]
    small = [0, 0, z_m, 0.001, 0, z_m, 0, 0.001, z_m]
    return big + small, normal * 6


def test_face_sample_takes_the_largest_triangle() -> None:
    triangles, norms = _square(0.02, [0.0, 0.0, 2.0])
    norms[9:12] = [0.0, 0.0, 1.0]  # a repeated normal, unscaled

    sample = ga.face_sample(triangles, norms)

    assert sample["point_mm"] == pytest.approx([3.333333, 3.333333, 20.0])
    assert sample["normal"] == [0.0, 0.0, 1.0]
    assert sample["normals"] == [[0.0, 0.0, 2.0], [0.0, 0.0, 1.0]]


def test_face_sample_caps_normals(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ga, "MAX_NORMALS", 1)
    triangles, norms = _square(0.0, [0.0, 0.0, 1.0])
    norms[3:6] = [0.0, 1.0, 0.0]

    assert len(ga.face_sample(triangles, norms)["normals"]) == 1


def test_face_sample_without_tessellation() -> None:
    triangles, norms = _square(0.0, [0.0, 0.0, 0.0])

    assert ga.face_sample(None, None) is None
    assert ga.face_sample(triangles, norms[:3]) is None
    assert ga.face_sample(triangles, norms) is None  # zero normal


# ---- draft -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("low", "high", "kind"),
    [
        (2.0, 90.0, "positive"),
        (-90.0, -2.0, "negative"),
        (-5.0, 5.0, "straddle"),
        (0.0, 0.5, "requires_draft"),
        (-3.0, 0.0, "requires_draft"),
    ],
)
def test_draft_class(low: float, high: float, kind: str) -> None:
    assert ga.draft_class(low, high, 1.0) == kind


def _face(index: int, normal: list[float], normals: list[list[float]] | None = None):
    return {
        "index": index,
        "surface": "plane",
        "area_mm2": 100.0,
        "point_mm": [0.0, 0.0, 0.0],
        "normal": normal,
        "normals": [normal] if normals is None else normals,
    }


def test_draft_report() -> None:
    tilt = [math.sin(math.radians(5)), -math.cos(math.radians(5)), 0.0]
    wall = [-math.cos(math.radians(5)), -math.sin(math.radians(5)), 0.0]
    faces = [
        _face(0, [0.0, 1.0, 0.0]),
        _face(1, wall),
        _face(2, [1.0, 0.0, 0.0]),
        _face(3, tilt, normals=[]),
        _face(4, wall, normals=[wall, [wall[0], -wall[1], 0.0]]),
    ]

    report = ga.draft_report(faces, _UP, 1.0)

    rows = report["faces"]
    assert [r["class"] for r in rows] == [
        "positive",
        "negative",
        "requires_draft",
        "negative",
        "straddle",
    ]
    assert rows[1]["draft_min_deg"] == rows[1]["draft_max_deg"] == -5.0
    assert rows[2]["draft_min_deg"] == 0.0
    assert report["counts"] == {
        "positive": 1,
        "negative": 2,
        "straddle": 1,
        "requires_draft": 1,
    }
    assert report["faces_requiring_draft"] == [2]
    assert report["pull_direction"] == [0.0, 1.0, 0.0]


# ---- thickness ---------------------------------------------------------------------


def test_thickness_rays() -> None:
    (ray,) = ga.thickness_rays([_face(0, [0.0, 0.0, 1.0])])

    assert ray["origin_mm"] == [0.0, 0.0, -0.001]
    assert ray["direction"] == [-0.0, -0.0, -1.0]


def test_thickness_report() -> None:
    faces = [_face(i, [0.0, 0.0, 1.0]) for i in range(3)]
    replies = [
        {"hits": [{"distance_mm": 19.999, "leaving": True}]},
        {"hits": [{"distance_mm": 1.499, "leaving": True}]},
        {"hits": []},
    ]

    plain = ga.thickness_report(faces, replies, None)
    limited = ga.thickness_report(faces, replies, 2.0)
    entering = ga.thickness_report(
        faces[:1], [{"hits": [{"distance_mm": 3.0, "leaving": False}]}], None
    )

    assert [r["thickness_mm"] for r in plain["faces"]] == [20.0, 1.5, None]
    assert (plain["min_thickness_mm"], plain["max_thickness_mm"]) == (1.5, 20.0)
    assert plain["unmeasured"] == [2]
    assert "thin_faces" not in plain
    assert limited["thin_faces"] == [1] and limited["thin_limit_mm"] == 2.0
    assert entering["min_thickness_mm"] is None


# ---- mixin over fakes --------------------------------------------------------------


class _ComFace:
    def __init__(self, z_m: float, normal: list[float], tessellated=True) -> None:
        self.triangles, self.norms = _square(z_m, normal)
        if not tessellated:
            self.triangles = None

    def GetTessTriangles(self, _no_cache: bool) -> Any:  # noqa: N802
        return self.triangles

    def GetTessNorms(self) -> Any:  # noqa: N802
        return self.norms


class _Inspector:
    faces: list[Any] = []

    def __init__(self, adapter: Any) -> None:
        self.adapter = adapter

    def _faces(self) -> list[tuple[int, Any]]:
        return [(0, f) for f in self.faces]

    def _try(self, fn: Any, default: Any = None) -> Any:
        return fn()

    def _surface(self, face: Any) -> tuple[Any, str]:
        return None, "plane"

    def _area_mm2(self, face: Any) -> float:
        return 100.0

    def _project(self, face: Any, point: Any) -> Any:
        return getattr(face, "projected", None)


class _Mixin(ga.SolidWorksGeometryAnalysisMixin):
    def __init__(self, model: Any = "model", rays: list[Any] | None = None) -> None:
        self.currentModel = model
        self.casts: list[int] = []
        self.ray_error = rays

    async def cast_rays(self, rays: list[dict[str, Any]]) -> AdapterResult:
        self.casts.append(len(rays))
        if self.ray_error is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error="ray failed")
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "rays": [
                    {"hits": [{"distance_mm": 9.999, "leaving": True}]} for _ in rays
                ]
            },
        )

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture(autouse=True)
def _fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(face_selection, "FaceInspector", _Inspector)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    _Inspector.faces = [
        _ComFace(0.01, [0.0, 0.0, 1.0]),
        _ComFace(0.0, [0.0, 0.0, -1.0]),
        _ComFace(0.0, [1.0, 0.0, 0.0], tessellated=False),
    ]


@pytest.mark.asyncio
async def test_draft_through_the_sampler() -> None:
    _Inspector.faces[1].projected = (0.001, 0.002, 0.0)

    result = await _Mixin().analyze_geometry("draft", [0, 0, 1], limit=3)

    assert result.is_success, result.error
    data = result.data
    assert [f["class"] for f in data["faces"]] == ["positive", "negative"]
    assert [f["index"] for f in data["faces"]] == [0, 1]
    assert data["faces"][0]["point_mm"] == pytest.approx([3.333333, 3.333333, 10.0])
    assert data["faces"][1]["point_mm"] == [1.0, 2.0, 0.0]
    assert (data["face_count"], data["analyzed"], data["truncated"]) == (3, 2, False)


@pytest.mark.asyncio
async def test_thickness_batches_rays(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ga, "RAY_BATCH", 1)
    mixin = _Mixin()

    result = await mixin.analyze_geometry("thickness", min_thickness_mm=5, limit=2)

    assert result.is_success, result.error
    assert mixin.casts == [1, 1]
    assert result.data["min_thickness_mm"] == 10.0
    assert result.data["thin_faces"] == []
    assert result.data["truncated"] is True


@pytest.mark.asyncio
async def test_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    bad = await _Mixin().analyze_geometry("curvature")
    no_model = await _Mixin(None).analyze_geometry("thickness")
    rays = await _Mixin(rays=[]).analyze_geometry("thickness")
    _Inspector.faces = [_ComFace(0.0, [1.0, 0.0, 0.0], tessellated=False)]
    no_faces = await _Mixin().analyze_geometry("thickness")
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    assembly = await _Mixin().analyze_geometry("thickness")

    assert bad.error.startswith("analysis_type must be one of")
    assert no_model.error == "No active model"
    assert rays.error == "ray failed"
    assert no_faces.error == "The part has no faces to analyze."
    assert assembly.error == "analyze_geometry needs an active part document."
