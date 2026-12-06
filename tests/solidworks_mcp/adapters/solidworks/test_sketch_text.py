"""Sketch text (``sketch_text``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #73): the text is
made by ``IModelDoc2.InsertSketchText`` and its height and font changed on
its own ``ITextFormat`` with one ``SetTextFormat(False, format)``.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import sketch_text as st
from solidworks_mcp.adapters.solidworks.sketch_edits import SolidWorksSketchEditsMixin

# ---- pure helpers ------------------------------------------------------------------


def test_text_request() -> None:
    assert st.text_request("AB", 5, 15) == {
        "text": "AB",
        "point_mm": [5.0, 15.0],
        "format": {},
    }
    full = st.text_request("PN 1", 0, 0.5, 8, " Arial ", True, False)
    assert full["format"] == {
        "height_mm": 8.0,
        "font": "Arial",
        "bold": True,
        "italic": False,
    }


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("", 0, 0), "text must be some characters"),
        ((" ", 0, 0), "text must be some characters"),
        ((5, 0, 0), "text must be some characters"),
        (("A\nB", 0, 0), "text must be one line"),
        (("A" * 201, 0, 0), "text must be one line"),
        (("A", "1", 0), "x must be a number"),
        (("A", 0, True), "y must be a number"),
        (("A", 0, float("nan")), "y must be a number"),
        (("A", 0, 0, 0), "height must be above 0"),
        (("A", 0, 0, 1001), "height must be above 0"),
        (("A", 0, 0, None, " "), "font must be a font name"),
        (("A", 0, 0, None, 3), "font must be a font name"),
        (("A", 0, 0, None, None, 1), "bold must be true or false"),
        (("A", 0, 0, None, None, None, "yes"), "italic must be true or false"),
    ],
)
def test_text_request_refusals(args: tuple[Any, ...], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        st.text_request(*args)


def test_describe() -> None:
    made = st.describe(
        "AB",
        (0.005, 0.015, 0.0),
        {"height": 0.003175, "font": "Arial", "bold": False, "italic": True},
        [1, 2, 3],
    )
    assert made == {
        "text": "AB",
        "position_mm": [5.0, 15.0],
        "height_mm": 3.175,
        "font": "Arial",
        "bold": False,
        "italic": True,
        "edge_count": 3,
    }
    assert st.describe(None, None, {}, None) == {
        "text": None,
        "position_mm": None,
        "height_mm": None,
        "font": None,
        "bold": None,
        "italic": None,
        "edge_count": 0,
    }


# ---- fake COM ----------------------------------------------------------------------


class _Format:
    def __init__(self) -> None:
        self.CharHeight = 0.003175
        self.TypeFaceName = "Century Gothic"
        self.Bold = False
        self.Italic = False


class _Text:
    def __init__(self, doc: _Doc, text: str, x: float, y: float) -> None:
        self.doc, self.Text, self.xy = doc, text, (x, y, 0.0)
        self.format = _Format()

    def GetTextFormat(self) -> Any:  # noqa: N802
        if self.doc.no_format:
            return None
        copy = _Format()
        copy.__dict__.update(self.format.__dict__)
        return copy

    def SetTextFormat(self, use_doc: bool, fmt: _Format) -> bool:  # noqa: N802
        self.doc.set_calls.append(use_doc)
        self.format = fmt
        return True

    def GetCoordinates(self) -> Any:  # noqa: N802
        return self.xy

    def GetEdges(self) -> Any:  # noqa: N802
        return () if self.doc.no_edges else tuple(range(4 * len(self.Text)))


class _Doc:
    def __init__(self) -> None:
        self.refuse = self.no_format = self.no_edges = False
        self.set_calls: list[bool] = []
        self.inserted: list[Any] = []

    def InsertSketchText(self, x, y, z, text, *rest):  # noqa: N802, ANN001, ANN201
        self.inserted.append((round(x * 1000, 3), round(y * 1000, 3), text, rest))
        return None if self.refuse else _Text(self, text, x, y)


class _Mixin(st.SolidWorksSketchTextMixin, SolidWorksSketchEditsMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Doc()
        self.currentSketchManager: Any = object()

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
    return _Mixin()


@pytest.mark.asyncio
async def test_plain_text_keeps_the_document_format(sketch: _Mixin) -> None:
    doc = sketch.currentModel

    made = await sketch.add_sketch_text("AB", 5, 15)

    assert made.data == {
        "text": "AB",
        "position_mm": [5.0, 15.0],
        "height_mm": 3.175,
        "font": "Century Gothic",
        "bold": False,
        "italic": False,
        "edge_count": 8,
    }
    assert doc.inserted == [(5.0, 15.0, "AB", (0, 0, 0, 100, 100))]
    assert doc.set_calls == []


@pytest.mark.asyncio
async def test_format_is_set_once(sketch: _Mixin) -> None:
    doc = sketch.currentModel

    made = await sketch.add_sketch_text("HI", 0, 0, 10, "Arial", True, True)

    assert made.data["height_mm"] == 10.0 and made.data["font"] == "Arial"
    assert made.data["bold"] is True and made.data["italic"] is True
    assert doc.set_calls == [False]


@pytest.mark.asyncio
async def test_refusals(sketch: _Mixin) -> None:
    doc = sketch.currentModel

    empty = await sketch.add_sketch_text("", 0, 0)
    doc.refuse = True
    refused = await sketch.add_sketch_text("A", 0, 0)
    doc.refuse, doc.no_format = False, True
    formatless = await sketch.add_sketch_text("A", 0, 0, 5)
    doc.no_format, doc.no_edges = False, True
    hollow = await sketch.add_sketch_text("A", 0, 0)
    sketch.currentSketchManager = None
    closed = await sketch.add_sketch_text("A", 0, 0)

    assert "text must be some characters" in (empty.error or "")
    assert "did not add the sketch text" in (refused.error or "")
    assert "did not give its format" in (formatless.error or "")
    assert "has no outline edges" in (hollow.error or "")
    assert "No active sketch" in (closed.error or "")


def test_text_without_a_format_reads_back_empty(sketch: _Mixin) -> None:
    doc = sketch.currentModel
    doc.no_format = True

    made = st.read_text(sketch, _Text(doc, "A", 0.001, 0.002))

    assert made["height_mm"] is None and made["position_mm"] == [1.0, 2.0]
