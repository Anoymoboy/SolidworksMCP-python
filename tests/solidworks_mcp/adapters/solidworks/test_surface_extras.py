"""Unit tests for the surfacing benchmark-gap mixin against fake COM objects."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import surface_extras, surface_faces
from solidworks_mcp.adapters.solidworks.surface_extras import (
    SolidWorksSurfaceExtrasMixin,
    check_edge_query,
    check_trace,
    polyline_length,
    resample,
    sample_evenly,
    trace_outline,
)

from .test_surface_edits import _EditManager, _EditModel
from .test_surfacing import _Body, _calls

# ---- pure helpers -------------------------------------------------------------------


def test_edge_query_inputs() -> None:
    assert check_edge_query(0, 200) is None
    assert "samples" in check_edge_query(201, 200)
    assert "samples" in check_edge_query(True, 200)
    assert "limit" in check_edge_query(0, 0)


def test_polyline_and_resample() -> None:
    line = [[0, 0, 0], [10, 0, 0], [10, 10, 0]]
    assert polyline_length(line) == 20
    assert resample(line, 3) == [[0, 0, 0], [10, 0, 0], [10, 10, 0]]
    assert resample(line, 1) == [[10, 0, 0]]
    assert resample(line, 5)[1] == [5, 0, 0]
    assert resample(line, 0) == []
    assert resample([[1, 2, 3]], 2) == [[1, 2, 3], [1, 2, 3]]
    # a zero-length step inside the polyline is skipped over
    assert resample([[0, 0, 0], [0, 0, 0], [4, 0, 0]], 3)[1] == [2, 0, 0]


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (("middle", 600, None, 60), "side must be one of"),
        (("bottom", 0, None, 60), "threshold"),
        (("bottom", 600, None, 1), "max_points"),
        (("bottom", 600, [0, 0, 5], 60), "pixel_box must be"),
        (("bottom", 600, [5, 0, 1, 1], 60), "col0 <= col1"),
    ],
)
def test_trace_inputs(args, problem) -> None:
    assert problem in check_trace(*args)


def test_good_trace_inputs() -> None:
    assert check_trace("left", 500, [0, 0, 10, 10], 2) is None


def _picture() -> tuple[list[int], int, int]:
    """4 x 3 pixels, white, with ink at (1, 0), (1, 2), (3, 1); (2, 2) is transparent."""
    width, height = 4, 3
    pixels = [255, 255, 255, 255] * (width * height)

    def put(col: int, row: int, rgba: list[int]) -> None:
        i = (row * width + col) * 4
        pixels[i : i + 4] = rgba

    for col, row in ((1, 0), (1, 2), (3, 1)):
        put(col, row, [0, 0, 0, 255])
    put(2, 2, [0, 0, 0, 0])
    return pixels, width, height


def test_trace_outline_from_each_side() -> None:
    pixels, w, h = _picture()
    assert trace_outline(pixels, w, h, "bottom", 600) == [(1, 2), (3, 1)]
    assert trace_outline(pixels, w, h, "top", 600) == [(1, 0), (3, 1)]
    assert trace_outline(pixels, w, h, "left", 600) == [(1, 0), (3, 1), (1, 2)]
    assert trace_outline(pixels, w, h, "right", 600) == [(1, 0), (3, 1), (1, 2)]
    # the box keeps the search to columns 0-2 and rows 0-1
    assert trace_outline(pixels, w, h, "bottom", 600, [0, 0, 2, 1]) == [(1, 0)]


def test_sample_evenly() -> None:
    assert sample_evenly([1, 2, 3], 5) == [1, 2, 3]
    assert sample_evenly(list(range(11)), 3) == [0, 5, 10]


# ---- fake COM ----------------------------------------------------------------------


class _Curve:
    def __init__(self, line: bool, circle: bool = False, tess: list | None = None):
        self.line, self.circle, self.tess = line, circle, tess

    def IsLine(self) -> bool:
        return self.line

    def IsCircle(self) -> bool:
        return self.circle

    def GetLength3(self, start: float, end: float) -> float:
        if self.tess is None and not self.line:
            raise RuntimeError("no length")
        return 0.02

    def GetTessPts(self, chord: float, length: float, start: Any, end: Any) -> Any:
        return self.tess


class _GeoEdge:
    def __init__(self, start, end, curve: _Curve, faces: int = 1) -> None:  # noqa: ANN001
        self.params = SimpleNamespace(
            StartPoint=[v / 1000 for v in start],
            EndPoint=[v / 1000 for v in end],
            UMinValue=0.0,
            UMaxValue=1.0,
        )
        self.curve = curve
        self.faces = faces

    def GetCurveParams3(self) -> Any:
        return self.params

    def GetCurve(self) -> Any:
        return self.curve

    def GetTwoAdjacentFaces2(self) -> tuple:
        return (object(), object() if self.faces == 2 else None)


class _Picture:
    def __init__(self) -> None:
        self.pixels, self.w, self.h = _picture()

    def GetPixelmapSize(self, cols: Any, rows: Any) -> None:
        cols.value, rows.value = self.w, self.h

    def GetSize(self, width: Any, height: Any) -> None:
        width.value, height.value = 0.004, 0.003

    def GetPixelmap(self) -> list[int]:
        return self.pixels

    def GetPointOnSketchFromPixel(self, col: int, row: int) -> Any:
        # 1 mm per pixel, row 0 at the top of a 3 mm tall picture
        return SimpleNamespace(ArrayData=[col / 1000, (2 - row) / 1000, 0.0])


class _Transform:
    def Inverse(self) -> str:
        return "inverse"


class _Point:
    def __init__(self, xyz: list[float]) -> None:
        self.xyz = list(xyz)

    def MultiplyTransform(self, transform: str) -> Any:
        assert transform == "inverse"
        x, y, _z = self.xyz
        # a Top-plane sketch: part (x, 0, -y)
        return SimpleNamespace(ArrayData=[x, 0.0, -y])


class _Manager(_EditManager):
    def InsertMirrorFeature2(self, *args) -> Any:
        return self.model.build(
            "InsertMirrorFeature2", args, "Mirror1", "MirrorPattern", 4000
        )


class _Model(_EditModel):
    def __init__(self) -> None:
        super().__init__()
        self.FeatureManager = _Manager(self)
        self.add("Front Plane", "RefPlane")
        self.pictures = [_Picture()]
        sketch = SimpleNamespace(
            GetSketchPictures=lambda: self.pictures,
            ModelToSketchTransform=_Transform(),
        )
        self.FeatureByName("Sketch1").GetSpecificFeature2 = lambda: sketch


class _Harness(SolidWorksSurfaceExtrasMixin):
    def __init__(self, model: _Model) -> None:
        self.currentModel = model
        self.swApp = SimpleNamespace(
            GetMathUtility=lambda: SimpleNamespace(CreatePoint=_Point)
        )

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
    """Plain values instead of VARIANTs, so the fakes run on any OS."""
    monkeypatch.setattr(surface_extras, "_array", list)
    monkeypatch.setattr(surface_extras, "_byref", lambda kind: SimpleNamespace(value=0))
    monkeypatch.setattr(surface_faces, "_array", list)


# ---- list_edges ---------------------------------------------------------------------


def _edged() -> _Model:
    model = _Model()
    model.solids.append(
        _Body(
            "Boss-Extrude1",
            [],
            [_GeoEdge([0, 0, 0], [20, 0, 0], _Curve(line=True), faces=2)],
        )
    )
    arc = [0, 0, 0, 0.01, 0.01, 0, 0.02, 0, 0]
    model.sheets.append(
        _Body(
            "Surface-Sweep1",
            [],
            [
                _GeoEdge([0, 0, 0], [20, 0, 0], _Curve(False, True, arc)),
                _GeoEdge([0, 0, 0], [5, 0, 0], _Curve(False, False, None)),
            ],
        )
    )
    return model


@pytest.mark.asyncio
async def test_list_edges_reads_solid_then_surface_bodies() -> None:
    result = await _Harness(_edged()).list_edges(samples=3)
    assert result.is_success, result.error
    edges = result.data["edges"]
    assert [(e["body"], e["body_kind"], e["curve"]) for e in edges] == [
        ("Boss-Extrude1", "solid", "line"),
        ("Surface-Sweep1", "surface", "circle"),
        ("Surface-Sweep1", "surface", "other"),
    ]
    line, arc, bare = edges
    assert line["start_mm"] == [0, 0, 0] and line["end_mm"] == [20, 0, 0]
    assert line["mid_mm"] == [10, 0, 0] and line["length_mm"] == 20
    assert line["open"] is False and arc["open"] is True
    assert arc["mid_mm"] == [10, 10, 0]
    assert arc["samples_mm"][1] == [10, 10, 0]
    # no tessellation and no length: the ends stand in, measured straight
    assert bare["length_mm"] == 5 and bare["mid_mm"] == [2.5, 0, 0]
    assert result.data["edge_count"] == 3 and result.data["truncated"] is False


@pytest.mark.asyncio
async def test_list_edges_filters() -> None:
    harness = _Harness(_edged())
    opened = await harness.list_edges(open_only=True)
    assert [e["body"] for e in opened.data["edges"]] == ["Surface-Sweep1"] * 2
    one = await harness.list_edges(body="Boss-Extrude1", limit=1)
    assert one.data["returned"] == 1 and "samples_mm" not in one.data["edges"][0]
    capped = await harness.list_edges(limit=1)
    assert capped.data["truncated"] is True and capped.data["edge_count"] == 3
    missing = await harness.list_edges(body="Nope")
    assert "No body named 'Nope'" in missing.error
    assert "samples" in (await harness.list_edges(samples=-1)).error


@pytest.mark.asyncio
async def test_list_edges_needs_a_part() -> None:
    harness = _Harness(_edged())
    harness._require_doc_type = lambda allowed, op: AdapterResult(  # type: ignore[method-assign]
        status=AdapterResultStatus.ERROR, error=f"{op} needs a part"
    )
    assert (await harness.list_edges()).error == "list_edges needs a part"
    assert (
        await harness.trace_sketch_picture("Sketch1")
    ).error == "trace_sketch_picture needs a part"


# ---- mirror_surface -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_mirror_surface_selects_bodies_and_plane() -> None:
    model = _Model()
    model.sheet("Surface-Trim1")
    result = await _Harness(model).mirror_surface(["Surface-Trim1"], "Front Plane")
    assert result.is_success, result.error
    assert result.data["feature"] == "Mirror1"
    assert model.picked == [("Surface-Trim1", 256)]
    assert ("Front Plane", 2, True) in model.selected
    assert _calls(model, "InsertMirrorFeature2") == [(True, False, False, True, 0)]

    await _Harness(model).mirror_surface(["Surface-Trim1"], "Front Plane", knit=False)
    assert _calls(model, "InsertMirrorFeature2")[-1][3] is False


@pytest.mark.asyncio
async def test_mirror_surface_errors() -> None:
    model = _Model()
    harness = _Harness(model)
    assert "surface_names" in (await harness.mirror_surface([], "Front Plane")).error
    assert "mirror_plane" in (await harness.mirror_surface(["A"], "")).error
    assert (
        "No surface body named 'A'"
        in (await harness.mirror_surface(["A"], "Front Plane")).error
    )
    model.sheet("A")
    model.builds = False
    assert (
        "built no mirror from surfaces ['A']"
        in (await harness.mirror_surface(["A"], "Front Plane")).error
    )


# ---- trace_sketch_picture -----------------------------------------------------------


@pytest.mark.asyncio
async def test_trace_maps_pixels_to_the_sketch_and_the_part() -> None:
    result = await _Harness(_Model()).trace_sketch_picture("Sketch1")
    assert result.is_success, result.error
    data = result.data
    assert data["pixels"] == [4, 3] and data["size_mm"] == [4, 3]
    assert data["mm_per_pixel"] == 1
    assert data["pixel_points"] == [[1, 2], [3, 1]]
    assert data["points_sketch_mm"] == [[1, 0], [3, 1]]
    assert data["points_mm"] == [[1, 0, 0], [3, 0, -1]]
    assert data["count"] == 2 and data["side"] == "bottom"


@pytest.mark.asyncio
async def test_trace_errors() -> None:
    model = _Model()
    harness = _Harness(model)
    assert (
        "No sketch named 'Nope'" in (await harness.trace_sketch_picture("Nope")).error
    )
    assert (
        "side must be"
        in (await harness.trace_sketch_picture("Sketch1", side="up")).error
    )
    assert (
        "picture_index"
        in (await harness.trace_sketch_picture("Sketch1", picture_index=-1)).error
    )
    model.pictures = []
    assert (
        "holds 0 picture(s); no picture_index 0"
        in (await harness.trace_sketch_picture("Sketch1")).error
    )


def test_the_variant_helper(monkeypatch) -> None:
    import sys

    made: list[tuple] = []
    fake_client = SimpleNamespace(VARIANT=lambda vt, value: made.append((vt, value)))
    fake_com = SimpleNamespace(VT_BYREF=0x4000, VT_R8=5, VT_I4=3)
    monkeypatch.setitem(sys.modules, "pythoncom", fake_com)
    monkeypatch.setitem(sys.modules, "win32com", SimpleNamespace(client=fake_client))
    monkeypatch.setitem(sys.modules, "win32com.client", fake_client)
    monkeypatch.undo()  # restore _byref itself; keep the module fakes below
    monkeypatch.setitem(sys.modules, "pythoncom", fake_com)
    monkeypatch.setitem(sys.modules, "win32com", SimpleNamespace(client=fake_client))
    monkeypatch.setitem(sys.modules, "win32com.client", fake_client)
    surface_extras._byref("double")
    surface_extras._byref("int")
    assert made == [(0x4005, 0), (0x4003, 0)]
