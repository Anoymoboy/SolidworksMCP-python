"""Intersection curves (``sketch_intersect``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #80): faces are
selected as entities, then ``Sketch3DIntersections`` adds the cut lines.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io, part_features
from solidworks_mcp.adapters.solidworks import sketch_edits as se
from solidworks_mcp.adapters.solidworks import sketch_intersect as si
from solidworks_mcp.adapters.solidworks.sketch_edits import SolidWorksSketchEditsMixin


def test_faces_request() -> None:
    assert si.faces_request([[0, 0, 10], (0, 20, 5)]) == [
        [0.0, 0.0, 10.0],
        [0.0, 20.0, 5.0],
    ]
    for bad in (None, [], "x"):
        with pytest.raises(ValueError, match="face_points_mm must be one or more"):
            si.faces_request(bad)
    with pytest.raises(ValueError, match=r"face_points_mm\[1\] must be a model point"):
        si.faces_request([[0, 0, 0], [1, 2]])


class _Face:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        if self.doc.refuse_select:
            return False
        self.doc.selected += 1
        return True


class _Doc:
    def __init__(self) -> None:
        self.selected = 0
        self.refuse_select = self.cuts_nothing = False
        self.lines: list[dict[str, Any]] = []

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.selected = 0

    def Sketch3DIntersections(self) -> None:  # noqa: N802
        if not self.cuts_nothing:
            for _ in range(self.selected):
                self.lines.append({"kind": "line", "length_mm": 40.0})


class _Mixin(si.SolidWorksSketchIntersectMixin, SolidWorksSketchEditsMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Doc()
        self.currentSketchManager: Any = object()
        self._sketch_entities: dict[str, Any] = {}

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


@pytest.fixture
def sketch(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(se, "_null", lambda: None)
    monkeypatch.setattr(se, "registered", lambda adapter: {})

    def rekey(adapter: Any, before: Any, edited: Any) -> dict[str, Any]:
        lines = adapter.currentModel.lines
        return {
            "segments": lines,
            "added": [f"Line_{i + 1}" for i in range(len(lines))],
            "removed": [],
        }

    monkeypatch.setattr(se, "rekey", rekey)
    monkeypatch.setattr(
        part_features,
        "resolve_faces",
        lambda adapter, items: [_Face(adapter.currentModel) for _ in items],
    )
    return _Mixin()


@pytest.mark.asyncio
async def test_four_faces(sketch: _Mixin) -> None:
    made = await sketch.sketch_intersection_curve(
        [[0, 0, 10], [0, 0, 0], [0, 20, 5], [0, -20, 5]]
    )

    assert made.data["faces"] == 4 and len(made.data["added"]) == 4


@pytest.mark.asyncio
async def test_refusals(sketch: _Mixin) -> None:
    doc = sketch.currentModel

    bad = await sketch.sketch_intersection_curve([])
    doc.refuse_select = True
    unselected = await sketch.sketch_intersection_curve([[0, 0, 10]])
    doc.refuse_select, doc.cuts_nothing = False, True
    nothing = await sketch.sketch_intersection_curve([[0, 0, 10]])
    sketch.currentSketchManager = None
    closed = await sketch.sketch_intersection_curve([[0, 0, 10]])

    assert "face_points_mm must be" in (bad.error or "")
    assert "did not select the face at [0.0, 0.0, 10.0]" in (unselected.error or "")
    assert "does not cut those faces" in (nothing.error or "")
    assert "No active sketch" in (closed.error or "")
