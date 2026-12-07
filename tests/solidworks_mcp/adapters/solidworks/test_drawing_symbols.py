"""Weld symbols, datum targets and layers (``drawing_symbols``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #93): a weld symbol
is set with ``SetText`` (texts 1-3 above the reference line, 5-7 below) and
``SetFieldWeld`` takes 1 (none) or 2 (flag up); a datum target adds to the
view's count; layers come from ``GetLayerManager``.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_symbols as sy
from solidworks_mcp.adapters.solidworks import io

# ---- pure helpers ------------------------------------------------------------------


def test_weld_request() -> None:
    made = sy.weld_request("V1", [30, 40, 10], "Fillet", 5.0, 50, "Both", True)
    assert made == {
        "view": "V1",
        "point": [30.0, 40.0, 10.0],
        "symbol": "fillet",
        "size": "5",
        "length": "50",
        "side": "both",
        "field_weld": True,
        "all_around": False,
    }
    assert sy.weld_request("V1", [0, 0, 0], "plug", 2.5, " 25-50 ")["size"] == "2.5"
    for args, message in (
        (("V", [0, 0], "fillet"), "edge_point_mm"),
        (("V", [0, 0, 0], "weird"), "symbol"),
        (("V", [0, 0, 0], "fillet", True), "size must be text"),
        (("V", [0, 0, 0], "fillet", float("nan")), "size must be a finite"),
        (("V", [0, 0, 0], "fillet", None, None, "top"), "side"),
        (("V", [0, 0, 0], "fillet", None, None, "arrow", 1), "field_weld"),
        (("V", [0, 0, 0], "fillet", None, None, "arrow", False, "y"), "all_around"),
    ):
        with pytest.raises(ValueError, match=message):
            sy.weld_request(*args)


def test_target_and_layer_requests() -> None:
    assert sy.target_request("V", [0, 0, 0], " b12 ")["label"] == "B12"
    with pytest.raises(ValueError, match="datum letter"):
        sy.target_request("V", [0, 0, 0], "12")
    assert sy.colour_value([255, 0, 0]) == 255
    assert sy.colour_value([0, 0, 255]) == 255 * 65536
    assert sy.colour_rgb(255 + 128 * 256) == [255, 128, 0]
    assert sy.colour_rgb(None) is None and sy.colour_rgb(True) is None
    for bad in ([255, 0], [256, 0, 0], [1.5, 0, 0], [True, 0, 0], "red"):
        with pytest.raises(ValueError, match="color must be"):
            sy.colour_value(bad)
    made = sy.layer_request(" Welds ", None, [0, 0, 0], True, False)
    assert made == {
        "name": "Welds",
        "description": "",
        "color": 0,
        "visible": True,
        "current": False,
    }
    for args, message in (
        (("a/b", None, [0, 0, 0], True, False), "name must be"),
        (("", None, [0, 0, 0], True, False), "name must be"),
        (("L", None, [0, 0, 0], "yes", False), "visible"),
        (("L", None, [0, 0, 0], True, 0), "current"),
    ):
        with pytest.raises(ValueError, match=message):
            sy.layer_request(*args)


# ---- fake COM ----------------------------------------------------------------------


class _Weld:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc
        self.texts: dict[int, str] = {}
        self.field, self.around = 1, False

    def SetText(self, top, left, symbol, right, stagger, contour):  # noqa: N802, ANN001, ANN201
        base = 1 if top else 5
        for i, text in enumerate((left, symbol, right)):
            self.texts[base + i] = text if not self.doc.garble else "?"
        return True

    def GetText(self, which: int) -> str:  # noqa: N802
        return self.texts.get(which, "")

    def SetFieldWeld(self, value: int) -> None:  # noqa: N802
        self.field = 1 if self.doc.stuck_flags else value

    def GetFieldWeld(self) -> int:  # noqa: N802
        return self.field

    def SetPeripheral(self, value: bool) -> None:  # noqa: N802
        self.around = value

    def GetPeripheral(self) -> bool:  # noqa: N802
        return self.around


class _View:
    def __init__(self) -> None:
        self.welds = self.targets = 0

    def GetWeldSymbolCount(self) -> int:  # noqa: N802
        return self.welds

    def GetDatumTargetSymCount(self) -> int:  # noqa: N802
        return self.targets


class _Layer:
    def __init__(self, name: str, desc: str, colour: int) -> None:
        self.Name, self.Description, self.Color = name, desc, colour
        self.Visible = self.Printable = True


class _Layers:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc
        self.layers: dict[str, _Layer] = {}
        self.current = "-None-"

    def AddLayer(self, name, desc, colour, style, width):  # noqa: N802, ANN001, ANN201
        if self.doc.refuse_layer:
            return 0
        self.layers[name] = _Layer(name, desc, colour)
        return 1

    def GetLayerList(self) -> tuple[str, ...]:  # noqa: N802
        return tuple(self.layers)

    def GetLayer(self, name: str) -> Any:  # noqa: N802
        return self.layers.get(name)

    def SetCurrentLayer(self, name: str) -> int:  # noqa: N802
        if not self.doc.stuck_current:
            self.current = name
        return 1

    def GetCurrentLayer(self) -> str:  # noqa: N802
        return self.current


class _Doc:
    def __init__(self) -> None:
        self.view = _View()
        self.mgr = _Layers(self)
        self.no_weld = self.no_target = self.garble = self.stuck_flags = False
        self.refuse_layer = self.stuck_current = self.no_manager = False

    def ClearSelection2(self, all_: bool) -> bool:  # noqa: N802
        return True

    def InsertWeldSymbol3(self) -> Any:  # noqa: N802
        if self.no_weld:
            return None
        self.view.welds += 1
        return _Weld(self)

    def InsertDatumTargetSymbol(self, label: str, *rest: Any) -> bool:  # noqa: N802
        if self.no_target:
            return False
        self.view.targets += 1
        return True

    def GetLayerManager(self) -> Any:  # noqa: N802
        return None if self.no_manager else self.mgr


class _Mixin(sy.SolidWorksDrawingSymbolsMixin):
    def __init__(self) -> None:
        self.currentModel = _Doc()
        self.selected: list[list[float]] = []

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _drawing_op(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))

    def _view_frame(self, name: str) -> dict[str, Any]:
        if name == "Nope":
            raise LookupError("No view named 'Nope'")
        return {"view": self.currentModel.view, "info": {"name": name}}

    def _select_points(self, frame: dict[str, Any], points: Any) -> Any:
        self.selected.extend(points)
        return [[0.0, 0.0]], ["edge"]


@pytest.fixture
def drawing(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    return _Mixin()


@pytest.mark.asyncio
async def test_weld_symbols(drawing: _Mixin) -> None:
    both = await drawing.add_weld_symbol(
        "Drawing View1", [30, 40, 10], "fillet", 5, 50, "both", True, True
    )
    arrow = await drawing.add_weld_symbol("Drawing View1", [60, 20, 10], "square", "3")
    other = await drawing.add_weld_symbol(
        "Drawing View1", [60, 20, 10], "bevel", None, None, "other"
    )

    assert both.data == {
        "view": "Drawing View1",
        "sides": {
            "other": {"size": "5", "symbol": "fillet", "length": "50"},
            "arrow": {"size": "5", "symbol": "fillet", "length": "50"},
        },
        "field_weld": True,
        "all_around": True,
        "weld_symbols": 1,
        "added": 1,
    }
    assert arrow.data["sides"] == {
        "arrow": {"size": "3", "symbol": "square", "length": ""}
    }
    assert arrow.data["field_weld"] is False and arrow.data["weld_symbols"] == 2
    assert list(other.data["sides"]) == ["other"]
    assert drawing.selected[0] == [30.0, 40.0, 10.0]


@pytest.mark.asyncio
async def test_weld_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    bad = await drawing.add_weld_symbol("V", [0, 0, 0], "weird")
    unknown = await drawing.add_weld_symbol("Nope", [0, 0, 0], "fillet")
    doc.no_weld = True
    refused = await drawing.add_weld_symbol("V", [0, 0, 0], "fillet")
    doc.no_weld, doc.garble = False, True
    garbled = await drawing.add_weld_symbol("V", [0, 0, 0], "fillet", 5)
    doc.garble, doc.stuck_flags = False, True
    stuck = await drawing.add_weld_symbol(
        "V", [0, 0, 0], "fillet", 5, None, "arrow", True
    )

    assert "symbol" in (bad.error or "")
    assert "No view named" in (unknown.error or "")
    assert "did not add a weld symbol" in (refused.error or "")
    assert "The weld symbol reads ['?', '?', '?']" in (garbled.error or "")
    assert "reads field weld False, all around False, not True, False" in (
        stuck.error or ""
    )


@pytest.mark.asyncio
async def test_datum_targets(drawing: _Mixin) -> None:
    made = await drawing.add_datum_target("Drawing View1", [30, 0, 10], "a1")
    bad = await drawing.add_datum_target("V", [0, 0, 0], "A")
    drawing.currentModel.no_target = True
    refused = await drawing.add_datum_target("V", [0, 0, 0], "A2")

    assert made.data == {"view": "Drawing View1", "label": "A1", "datum_targets": 1}
    assert "datum letter" in (bad.error or "")
    assert "did not add datum target A2" in (refused.error or "")


@pytest.mark.asyncio
async def test_layers(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    made = await drawing.add_drawing_layer(
        "Welds", "weld notes", [255, 0, 0], False, True
    )
    plain = await drawing.add_drawing_layer("Notes")
    dup = await drawing.add_drawing_layer("Welds")
    bad = await drawing.add_drawing_layer("a|b")
    listed = await drawing.list_drawing_layers()
    doc.refuse_layer = True
    refused = await drawing.add_drawing_layer("Refused")
    doc.refuse_layer, doc.stuck_current = False, True
    stuck = await drawing.add_drawing_layer("Other", current=True)
    doc.no_manager = True
    no_manager = await drawing.list_drawing_layers()

    assert made.data == {
        "name": "Welds",
        "description": "weld notes",
        "color": [255, 0, 0],
        "visible": False,
        "printable": True,
        "current": True,
    }
    assert plain.data["visible"] and not plain.data["current"]
    assert "already has a layer 'Welds'" in (dup.error or "")
    assert "name must be" in (bad.error or "")
    assert listed.data["count"] == 2
    assert [layer["current"] for layer in listed.data["layers"]] == [True, False]
    assert "did not add layer 'Refused' (code 0)" in (refused.error or "")
    assert "did not make 'Other' the current layer" in (stuck.error or "")
    assert "no layer manager" in (no_manager.error or "")


@pytest.mark.asyncio
async def test_a_layer_that_stays_shown(
    drawing: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        _Layer,
        "__setattr__",
        lambda self, k, v: object.__setattr__(self, k, True if k == "Visible" else v),
    )
    stuck = await drawing.add_drawing_layer("Shown", visible=False)

    assert "left layer 'Shown' shown" in (stuck.error or "")


def test_read_layer_misses(drawing: _Mixin) -> None:
    assert sy.read_layer(drawing, drawing.currentModel.mgr, "None") is None
