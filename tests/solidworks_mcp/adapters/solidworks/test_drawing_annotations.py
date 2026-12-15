"""Drawing annotation edits (``drawing_annotations``), pure and over fake COM.

The fakes follow the 2026-12-12 probes (com-api-pitfalls #119): each view
chains its annotations; notes set and read their text; dimensions set and
read text parts 2-5; ``SetPosition2`` moves either in sheet metres;
``Select2`` then ``DeleteSelection2`` deletes one; ``IView.ShowExploded``
explodes a view and ``IsExploded`` reads it.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_annotations as da
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io as sw_io

# ---- pure helpers ------------------------------------------------------------------


def test_edit_request() -> None:
    assert da.edit_request(
        " RD1 ", " Drawing View1 ", None, [150, 200], {"suffix": " TYP", "prefix": None}
    ) == {
        "name": "RD1",
        "view": "Drawing View1",
        "text": None,
        "position_mm": [150.0, 200.0],
        "dimension_text": {"suffix": " TYP"},
    }
    note = da.edit_request("DetailItem2", "  ", "NEW")
    assert (note["view"], note["text"]) == (None, "NEW")
    cleared = da.edit_request("RD1", dimension_text={"prefix": ""})
    assert cleared["dimension_text"] == {"prefix": ""}
    for args, message in (
        (("",), "name must name it"),
        (("RD1",), "Nothing to change"),
        (("N", None, "  "), "text must be the note's new words"),
        (("N", None, None, [1, 2, 3]), "position_mm must be"),
        (("N", None, None, [1, True]), "position_mm must be"),
        (("N", None, None, [1, -2]), "position_mm must be"),
        (("N", None, None, None, {"middle": "x"}), "middle is not a dimension text"),
        (("N", None, None, None, {"suffix": 3}), "suffix must be text"),
    ):
        with pytest.raises(ValueError, match=message):
            da.edit_request(*args)


def test_find() -> None:
    rows = [
        {"view": "Sheet1", "name": "DetailItem2"},
        {"view": "Drawing View1", "name": "RD1"},
        {"view": "Drawing View2", "name": "RD1"},
    ]
    assert da.find(rows, "detailitem2", None) is rows[0]
    assert da.find(rows, "RD1", "drawing view2") is rows[2]
    with pytest.raises(ValueError, match="Several views have an annotation named"):
        da.find(rows, "RD1", None)
    with pytest.raises(LookupError, match=r"No annotation named 'X' in view 'V'"):
        da.find(rows, "X", "V")
    with pytest.raises(LookupError, match="the drawing has: none"):
        da.find([], "X", None)


# ---- fake COM ------------------------------------------------------------------------


class _Note:
    def __init__(self, text: str) -> None:
        self.text, self.refuse, self.lie = text, False, False

    def SetText(self, text: str) -> bool:  # noqa: N802
        if self.refuse:
            return False
        self.text = text + (" (changed)" if self.lie else "")
        return True

    def GetText(self) -> str:  # noqa: N802
        return self.text


class _DimText:
    def __init__(self) -> None:
        self.parts: dict[int, str] = {}
        self.deaf = False

    def SetText(self, which: int, text: str) -> None:  # noqa: N802
        if not self.deaf:
            self.parts[which] = text

    def GetText(self, which: int) -> str:  # noqa: N802
        return self.parts.get(which, "")


class _Ann:
    def __init__(self, view: _View, name: str, kind: int, owner: int = 1) -> None:
        self.view, self.name, self.kind, self.OwnerType = view, name, kind, owner
        self.position = [0.05, 0.05, 0.0]
        self.specific: Any = _Note("OLD") if kind == 6 else _DimText()
        self.fixed = self.unselectable = False

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetName(self) -> str:  # noqa: N802
        return self.name

    def GetNext3(self) -> _Ann | None:  # noqa: N802
        index = self.view.anns.index(self)
        return self.view.anns[index + 1] if index + 1 < len(self.view.anns) else None

    def GetPosition(self) -> list[float]:  # noqa: N802
        return self.position

    def SetPosition2(self, x: float, y: float, z: float) -> bool:  # noqa: N802
        if self.fixed:
            return False
        self.position = [x, y, z]
        return True

    def GetSpecificAnnotation(self) -> Any:  # noqa: N802
        return self.specific

    def Select2(self, append: bool, mark: int) -> bool:  # noqa: N802
        if self.unselectable:
            return False
        self.view.drawing.selected = self
        return True


class _View:
    def __init__(self, drawing: _Drawing, name: str) -> None:
        self.drawing, self.name = drawing, name
        self.anns: list[_Ann] = []
        self.exploded, self.stuck = False, False

    def GetName2(self) -> str:  # noqa: N802
        return self.name

    def GetFirstAnnotation3(self) -> _Ann | None:  # noqa: N802
        return self.anns[0] if self.anns else None

    def GetNextView(self) -> _View | None:  # noqa: N802
        views = self.drawing.views
        index = views.index(self)
        return views[index + 1] if index + 1 < len(views) else None

    def ShowExploded(self, show: bool) -> bool:  # noqa: N802
        if not self.stuck:
            self.exploded = show
        return True

    def IsExploded(self) -> bool:  # noqa: N802
        return self.exploded


class _Drawing:
    def __init__(self) -> None:
        self.views: list[_View] = []
        self.selected: _Ann | None = None
        self.keep = False
        sheet = self.add_view("Sheet1")
        sheet.anns.append(_Ann(sheet, "DetailItem2", 6))
        sheet.anns.append(_Ann(sheet, "Title", 6, owner=2))  # the sheet format's
        front = self.add_view("Drawing View1")
        front.anns.append(_Ann(front, "RD1", 4))
        front.anns.append(_Ann(front, "DetailItem1", 13))
        self.Extension = SimpleNamespace(DeleteSelection2=self._delete)

    def add_view(self, name: str) -> _View:
        view = _View(self, name)
        self.views.append(view)
        return view

    def GetFirstView(self) -> _View:  # noqa: N802
        return self.views[0]

    def GetType(self) -> int:  # noqa: N802
        return 3

    def ClearSelection2(self, everything: bool) -> bool:  # noqa: N802
        self.selected = None
        return True

    def _delete(self, options: int) -> bool:
        if self.selected is not None and not self.keep:
            self.selected.view.anns.remove(self.selected)
        return True


class _Adapter(da.SolidWorksDrawingAnnotationsMixin):
    def __init__(self, model: Any = "default") -> None:
        self.currentModel = _Drawing() if model == "default" else model

    def _handle_com_operation(self, name, operation, *args):  # noqa: ANN001, ANN202
        try:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS, data=operation(*args)
            )
        except Exception as e:  # noqa: BLE001 - mirror the real adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )

    def _attempt(self, operation, default=None):  # noqa: ANN001, ANN202
        try:
            return operation()
        except Exception:  # noqa: BLE001
            return default

    def _get_attr_or_call(self, obj, name):  # noqa: ANN001, ANN202
        value = getattr(obj, name)
        return value() if callable(value) else value


@pytest.fixture(autouse=True)
def _plain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sw_io._sw_type_info, "flagged", lambda obj, *names: obj)
    monkeypatch.setattr(dv, "_drawing", lambda adapter: adapter.currentModel)


def _ann(adapter: _Adapter, name: str) -> _Ann:
    return next(a for v in adapter.currentModel.views for a in v.anns if a.name == name)


@pytest.mark.asyncio
async def test_edit_a_note_and_a_dimension() -> None:
    adapter = _Adapter()

    note = await adapter.edit_drawing_annotation(
        "detailitem2", text="DEBURR", position_mm=[100, 120]
    )
    dim = await adapter.edit_drawing_annotation(
        "RD1", "Drawing View1", dimension_text={"suffix": " TYP", "prefix": "2X "}
    )
    tag = await adapter.edit_drawing_annotation("DetailItem1", position_mm=[10, 20])

    assert note.data == {
        "view": "Sheet1",
        "name": "DetailItem2",
        "type": "note",
        "position_mm": [100.0, 120.0],
        "old_position_mm": [50.0, 50.0],
        "new_position_mm": [100.0, 120.0],
        "text": "DEBURR",
    }
    assert dim.data["dimension_text"] == {
        "prefix": "2X ",
        "suffix": " TYP",
        "callout_above": "",
        "callout_below": "",
    }
    assert dim.data["position_mm"] == [50.0, 50.0]
    assert tag.data == {
        "view": "Drawing View1",
        "name": "DetailItem1",
        "type": "center_mark",
        "position_mm": [10.0, 20.0],
        "old_position_mm": [50.0, 50.0],
        "new_position_mm": [10.0, 20.0],
    }


@pytest.mark.asyncio
async def test_edit_refusals() -> None:
    adapter = _Adapter()
    bad = await adapter.edit_drawing_annotation("RD1")
    sheet_format = await adapter.edit_drawing_annotation("Title", text="X")
    text_on_dim = await adapter.edit_drawing_annotation("RD1", text="60")
    parts_on_note = await adapter.edit_drawing_annotation(
        "DetailItem2", dimension_text={"suffix": "x"}
    )
    _ann(adapter, "DetailItem2").specific.refuse = True
    refused = await adapter.edit_drawing_annotation("DetailItem2", text="X")
    _ann(adapter, "DetailItem2").specific.refuse = False
    _ann(adapter, "DetailItem2").specific.lie = True
    lied = await adapter.edit_drawing_annotation("DetailItem2", text="X")
    _ann(adapter, "RD1").specific.deaf = True
    deaf = await adapter.edit_drawing_annotation("RD1", dimension_text={"suffix": "x"})
    _ann(adapter, "RD1").fixed = True
    stuck = await adapter.edit_drawing_annotation("RD1", position_mm=[1, 1])
    _ann(adapter, "RD1").position = [0.0]
    unplaced = await adapter.edit_drawing_annotation(
        "RD1", dimension_text={"suffix": ""}
    )
    none = await _Adapter(model=None).edit_drawing_annotation("RD1", text="X")

    assert "Nothing to change" in (bad.error or "")
    assert "No annotation named 'Title'" in (sheet_format.error or "")
    assert "update_title_block" in (sheet_format.error or "")
    assert "RD1 is a dimension: text edits a note" in (text_on_dim.error or "")
    assert "DetailItem2 is a note: prefix, suffix" in (parts_on_note.error or "")
    assert "did not set DetailItem2's text" in (refused.error or "")
    assert "did not keep text of DetailItem2" in (lied.error or "")
    assert "did not keep suffix of RD1" in (deaf.error or "")
    assert "did not move RD1" in (stuck.error or "")
    assert unplaced.data["position_mm"] is None
    assert none.error == "No active model"


@pytest.mark.asyncio
async def test_delete() -> None:
    adapter = _Adapter()

    gone = await adapter.delete_drawing_annotation("DetailItem2", " ")
    bad = await adapter.delete_drawing_annotation(" ")
    missing = await adapter.delete_drawing_annotation("DetailItem2", "Sheet1")
    _ann(adapter, "RD1").unselectable = True
    unselected = await adapter.delete_drawing_annotation("RD1")
    _ann(adapter, "RD1").unselectable = False
    adapter.currentModel.keep = True
    kept = await adapter.delete_drawing_annotation("RD1")

    assert gone.data == {
        "deleted": {"view": "Sheet1", "name": "DetailItem2", "type": "note"},
        "count": 2,
        "annotations": [
            {"view": "Drawing View1", "name": "RD1", "type": "dimension"},
            {"view": "Drawing View1", "name": "DetailItem1", "type": "center_mark"},
        ],
    }
    assert "name must name it" in (bad.error or "")
    assert "No annotation named 'DetailItem2' in view 'Sheet1'" in (missing.error or "")
    assert "did not select RD1" in (unselected.error or "")
    assert "did not delete RD1" in (kept.error or "")


@pytest.mark.asyncio
async def test_explode_a_view(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _Adapter()
    front = adapter.currentModel.views[1]
    monkeypatch.setattr(dv, "find_view", lambda a, name: front)
    monkeypatch.setattr(
        dv,
        "read",
        lambda a, found: {
            "name": found.name,
            "scale_decimal": 2.0,
            "outline_mm": [0, 0, 289.0 if found.exploded else 89.0, 70],
        },
    )

    out = await adapter.set_drawing_view_exploded("drawing view1", True)
    back = await adapter.set_drawing_view_exploded("Drawing View1", False)
    bad = await adapter.set_drawing_view_exploded(" ", True)
    not_bool = await adapter.set_drawing_view_exploded("Drawing View1", "yes")  # type: ignore[arg-type]
    front.stuck = True
    flat = await adapter.set_drawing_view_exploded("Drawing View1", True)
    front.exploded = True
    stays = await adapter.set_drawing_view_exploded("Drawing View1", False)

    assert out.data == {
        "view": "Drawing View1",
        "exploded": True,
        "scale": 2.0,
        "outline_mm": [0, 0, 289.0, 70],
        "outline_before_mm": [0, 0, 89.0, 70],
    }
    assert back.data["exploded"] is False
    assert "view must name it" in (bad.error or "")
    assert "exploded must be true" in (not_bool.error or "")
    assert "did not explode: its model has no exploded view" in (flat.error or "")
    assert "did not collapse view 'Drawing View1'" in (stays.error or "")
