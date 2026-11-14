"""Unit tests for hem width (``sheet_metal_hems``), over a fake SOLIDWORKS part.

The fake edge runs 18.354 -> 91.646 mm along y at x = 18, z = 1.2 (sheet metal benchmark
Q6's hem edge); its thin end face is the x = 18 plane. A split line makes the
middle edge's ends the inset points, as SOLIDWORKS does.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import sheet_metal_hems as hems
from solidworks_mcp.adapters.solidworks.sheet_metal_hems import (
    HemWidthSplitter,
    check_hem_width_inputs,
    inset_points,
    ordered_ends,
)

START = (0.018, 0.018354, 0.0012)
END = (0.018, 0.091646, 0.0012)


class _Vertex:
    def __init__(self, point):
        self.point = point

    def GetPoint(self):
        return self.point


class _Face:
    def __init__(self, area, normal=(1.0, 0.0, 0.0), box=None):
        self.area = area
        self.Normal = normal
        self.box = box

    def GetArea(self):
        return self.area

    def GetBox(self):
        return self.box


class _Edge:
    def __init__(self, model, start=START, end=END):
        self.model = model
        self.start = _Vertex(start)
        self.end = _Vertex(end)

    def GetStartVertex(self):
        return self.start

    def GetEndVertex(self):
        return self.end

    def GetTwoAdjacentFaces2(self):
        return self.model.adjacent


class _Sketch:
    def __init__(self, model):
        self.model = model

    def Select2(self, append, mark):
        self.model.log.append(("sketch", mark))
        return self.model.sketch_selectable


class _Maths:
    """IMathUtility: sketch coordinates are model y and z (the x = 18 face)."""

    def CreatePoint(self, array):
        values = list(getattr(array, "value", array))
        sketch = (values[1], values[2], 0.0)
        return SimpleNamespace(
            MultiplyTransform=lambda _t: SimpleNamespace(ArrayData=sketch)
        )


class _Model:
    def __init__(self):
        self.end_face = _Face(
            0.0880e-6 * 1000, box=(0.018, 0.018354, 0.0, 0.018, 0.091646, 0.0012)
        )
        self.big_face = _Face(1.0)
        self.adjacent: Any = (self.big_face, None, self.end_face)
        self.lines: list[tuple] = []
        self.log: list[Any] = []
        self.line_ok = True
        self.sketch_selectable = True
        self.splits = True
        self.split = False
        self.SketchManager = SimpleNamespace(CreateLine=self._line)

    def _line(self, *args):
        self.lines.append(args)
        return SimpleNamespace() if self.line_ok else None

    def ClearSelection2(self, _all):
        self.log.append("clear")

    def InsertSketch2(self, _rebuild):
        self.log.append("sketch-mode")

    def GetActiveSketch2(self):
        return SimpleNamespace(ModelToSketchTransform="xform")

    def InsertSplitLineProject(self, directional, flip):
        self.log.append(("split", directional, flip))
        self.split = self.splits


class _Picker:
    def __init__(self, adapter):
        self.model = adapter.currentModel

    def nearest(self, getter, point):
        self.model.log.append(
            ("nearest", getter, tuple(round(v * 1000, 3) for v in point))
        )
        found = (
            self.model.face_again
            if hasattr(self.model, "face_again")
            else (
                self.model.end_face,
                0.0,
            )
        )
        return found

    def select(self, entity, append, mark=0):
        self.model.log.append(("select", entity is self.model.end_face, append, mark))
        return getattr(self.model, "face_selectable", True)


class _Adapter:
    def __init__(self, model):
        self.currentModel = model
        self.swApp = SimpleNamespace(GetMathUtility=lambda: _Maths())
        self.edge = _Edge(model)

    def _attempt(self, operation, default=None):
        try:
            return operation()
        except Exception:
            return default

    def _sm_latest(self, type_name):
        assert type_name == "ProfileFeature"
        return _Sketch(self.currentModel)

    def _sm_edges(self, points):
        model = self.currentModel
        if not model.split:
            return [self.edge]
        first, last = (
            [v / 1000 for v in model.expect[0]],
            [v / 1000 for v in model.expect[1]],
        )
        return [_Edge(model, tuple(first), tuple(last))]


@pytest.fixture(autouse=True)
def _fakes(monkeypatch) -> None:
    monkeypatch.setattr(hems, "_BodyEntityPicker", _Picker)


def _splitter(model: _Model | None = None) -> tuple[HemWidthSplitter, _Model]:
    model = model or _Model()
    model.expect = ([18.0, 20.354, 1.2], [18.0, 89.646, 1.2])
    return HemWidthSplitter(_Adapter(model)), model


# ---- pure helpers ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ((0, 0, 0), None),
        ((2, 2, 0.5), None),
        ((-1, 0, 0), "inset_start_mm must be 0 or more"),
        ((0, math.nan, 0), "inset_end_mm must be 0 or more"),
        ((0, 0, -0.1), "miter_gap_mm must be 0 or more"),
    ],
)
def test_check_hem_width_inputs(args, problem) -> None:
    assert check_hem_width_inputs(*args) == problem


def test_ordered_ends_start_at_the_lower_end_along_the_edge() -> None:
    a, b = [18, 91.6, 1.2], [18, 18.3, 1.2]
    assert ordered_ends(a, b) == (b, a)
    assert ordered_ends(b, a) == (b, a)
    # The axis the edge runs most along decides, not x.
    assert ordered_ends([5, 0, 0], [4, 10, 0]) == ([5, 0, 0], [4, 10, 0])


def test_inset_points() -> None:
    first, last = inset_points([0, 0, 0], [0, 10, 0], 2, 3)
    assert first == pytest.approx([0, 2, 0])
    assert last == pytest.approx([0, 7, 0])
    with pytest.raises(ValueError, match="must be less than the edge's length"):
        inset_points([0, 0, 0], [0, 10, 0], 6, 4)


# ---- splitting ------------------------------------------------------------------


def test_split_draws_a_line_at_each_inset_and_hems_the_middle() -> None:
    splitter, model = _splitter()

    result = splitter.split(splitter._adapter.edge, 2, 2)

    assert result["edge_mm"] == [
        pytest.approx([18, 18.354, 1.2]),
        pytest.approx([18, 91.646, 1.2]),
    ]
    assert result["hem_edge_mm"] == [
        pytest.approx([18, 20.354, 1.2]),
        pytest.approx([18, 89.646, 1.2]),
    ]
    assert result["middle_mm"] == pytest.approx([18, 55, 1.2])
    # Two lines across the end face (sketch y = model y), at the insets.
    assert [round(line[0] * 1000, 3) for line in model.lines] == [20.354, 89.646]
    assert all(line[0] == line[3] for line in model.lines)
    # The sketch on mark 4, the end face (found again by its box centre) on mark 1.
    assert ("sketch", 4) in model.log
    assert ("select", True, True, 1) in model.log
    assert ("nearest", "GetFaces", (18.0, 55.0, 0.6)) in model.log
    assert ("split", False, False) in model.log


def test_split_with_one_inset_draws_one_line() -> None:
    splitter, model = _splitter()
    model_expect = ([18.0, 23.354, 1.2], [18.0, 91.646, 1.2])

    def edges(points):
        return [_Edge(model, *(tuple(v / 1000 for v in p) for p in model_expect))]

    splitter._adapter._sm_edges = edges

    result = splitter.split(splitter._adapter.edge, 5, 0)

    assert len(model.lines) == 1
    assert result["hem_edge_mm"][1] == pytest.approx([18, 91.646, 1.2])


def test_split_without_a_face_box_still_reaches_across() -> None:
    model = _Model()
    model.end_face.box = None
    splitter, model = _splitter(model)

    splitter.split(splitter._adapter.edge, 2, 2)

    # 10 mm each side of the inset point, across the face (along z).
    assert model.lines[0][1] == pytest.approx(0.0112)
    assert ("nearest", "GetFaces", (18.0, 18.354, 1.2)) in model.log


def _unreadable_vertex(model):
    model.adapter.edge.start = _Vertex(None)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (_unreadable_vertex, "Could not read the hem edge's ends"),
        (lambda m: setattr(m, "adjacent", ()), "Could not read the faces beside"),
        (lambda m: setattr(m.end_face, "Normal", None), "is not flat"),
        (lambda m: setattr(m.end_face, "Normal", (0, 1, 0)), "is not flat"),
        (lambda m: setattr(m, "face_selectable", False), "Could not select the hem"),
        (lambda m: setattr(m, "line_ok", False), "could not draw the hem's split"),
        (lambda m: setattr(m, "face_again", None), "Could not find the hem edge's"),
        (
            lambda m: setattr(m, "face_again", (m.end_face, 0.001)),
            "Could not find the hem edge's",
        ),
        (
            lambda m: setattr(m, "sketch_selectable", False),
            "Could not select the split line sketch",
        ),
        (lambda m: setattr(m, "splits", False), "did not split the hem edge"),
    ],
)
def test_split_failures(change, message) -> None:
    splitter, model = _splitter()
    model.adapter = splitter._adapter
    change(model)

    with pytest.raises((RuntimeError, ValueError), match=message):
        splitter.split(splitter._adapter.edge, 2, 2)


def test_split_refuses_insets_longer_than_the_edge() -> None:
    splitter, _model = _splitter()

    with pytest.raises(ValueError, match="less than the edge's length"):
        splitter.split(splitter._adapter.edge, 40, 40)


def test_face_selection_on_mark_1_can_fail() -> None:
    splitter, model = _splitter()
    calls = {"n": 0}

    def select(entity, append, mark=0):
        calls["n"] += 1
        return calls["n"] == 1  # the sketch-plane pick works, mark 1 does not

    original = _Picker.select
    _Picker.select = lambda self, e, a, m=0: select(e, a, m)
    try:
        with pytest.raises(RuntimeError, match="Could not select the hem edge's end"):
            splitter.split(splitter._adapter.edge, 2, 2)
    finally:
        _Picker.select = original
